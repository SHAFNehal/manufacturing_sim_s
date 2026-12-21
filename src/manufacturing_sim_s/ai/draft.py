"""Review incomplete models without importing or executing model-generated code."""
from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
except ModuleNotFoundError as exc:
    raise ImportError("Install manufacturing-sim-s[ai] to review plant drafts.") from exc

from ..planning import ProductionPlan
from ..components import CREW_ROLES, Staffing, Combiner, Separator, Forklift, ResourcePool, AGV, Buffer, Machine, Product, Sink, Source, Worker
from ..exceptions import PlantConfigurationError
from ..extensions import ToolWear
from ..plant import Plant
from ..policies import FailureProfile, ShiftSchedule
from ..handling import FIXED, VEHICLES
from .schema import DRAFT_SCHEMA, DRIVEN
from .station_fields import PROFILES, configure

_VALIDATOR = Draft202012Validator(DRAFT_SCHEMA)
_TYPES = {cls.__name__: cls for cls in (Source, Machine, Sink, Buffer, Worker, Combiner, Separator)}
_TYPES.update(dict.fromkeys(PROFILES, Machine))
_TYPES.update(VEHICLES)
_TYPES.update(FIXED)
_MOBILE = {"Worker", *VEHICLES}


@dataclass(frozen=True)
class Issue:
    path: str
    message: str
    level: str = "blocking"


@dataclass(frozen=True)
class Review:
    issues: tuple[Issue, ...]

    @property
    def questions(self) -> list[str]:
        """Ask about blocking issues before estimates, four at a time."""
        return [i.message for level in ("blocking", "confirm")
                for i in self.issues if i.level == level][:4]

    @property
    def ready(self) -> bool:
        """True when the model can be previewed and submitted for approval."""
        return all(i.level != "blocking" for i in self.issues)


def _validate_structure(data):
    try:
        json.dumps(data, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise PlantConfigurationError("Draft values must be finite JSON data.") from exc
    error = next(_VALIDATOR.iter_errors(data), None)
    if error:
        raise PlantConfigurationError(f"{error.json_path}: {error.message}")


class PlantDraft:
    """Editable draft. Approval applies only to the current in-memory revision."""

    def __init__(self, data=None):
        self._data = deepcopy(data if data is not None else {"draft_version": 1})
        _validate_structure(self._data)
        self._approved = False

    def to_dict(self) -> dict:
        return deepcopy(self._data)

    @classmethod
    def load(cls, path):
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def save(self, path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self._data, indent=2, allow_nan=False), encoding="utf-8")
        return target

    def export_tables(self, folder):
        """Write planning tables, product routes and handoffs for local spreadsheet editing."""
        from ..tables import write_table
        path = ProductionPlan.from_records(self._data.get("production", {})).to_csv(folder)
        for key, rows in {
            "products": [dict(id=k, route=",".join(v)) for k, v in self._data.get("products", {}).items()],
            "connections": [dict(edge=k, handler=v) for k, v in self._data.get("connections", {}).items()],
        }.items():
            with (path / f"{key}.csv").open("w", encoding="utf-8", newline="") as stream:
                write_table(key, rows, stream)
        return path

    def with_tables(self, folder):
        """Return a reviewed copy, leaving this revision and its approval untouched."""
        from ..tables import read_table
        data = self.to_dict()
        data.update(draft_version=2, production=ProductionPlan.from_csv(folder).to_records())
        for key in ("products", "connections"):
            path = Path(folder) / f"{key}.csv"
            if not path.exists():
                continue
            with path.open(encoding="utf-8-sig", newline="") as stream:
                rows = read_table(key, stream)
            data[key] = {}
            for i, row in enumerate(rows, 2):
                name = row.get("id" if key == "products" else "edge")
                if not name or name in data[key]:
                    raise PlantConfigurationError(f"{key}.csv row {i}: missing or duplicate ID")
                data[key][name] = ([s.strip() for s in row.get("route", "").split(",")]
                                   if key == "products" else row.get("handler", ""))
        data["provenance"] = {k: v for k, v in data.get("provenance", {}).items()
                              if k.split(".")[0] not in {"production", "products", "connections"}}
        draft = PlantDraft(data)
        draft._validated()
        return draft

    def update(self, path: str, value, *, source="supplied"):
        """Set a field such as components.mill.processing_time. None clears it."""
        keys = path.split(".")
        if (keys[0] not in {"plant", "components", "products", "connections", "units", "production", "pools"}
                or len(keys) not in ((2, 3) if keys[0] == "components" else (2,))):
            raise PlantConfigurationError(f"Invalid draft field {path!r}.")
        data = self.to_dict()
        if keys[0] in {"production", "pools"}:
            data["draft_version"] = 2
        parent = data
        for key in keys[:-1]:
            parent = parent.setdefault(key, {})
        provenance = data.setdefault("provenance", {})
        for existing in list(provenance):
            if existing.startswith(path + "."):
                del provenance[existing]
        if value is None:
            parent.pop(keys[-1], None)
            provenance.pop(path, None)
        else:
            parent[keys[-1]] = deepcopy(value)
            provenance[path] = source
        _validate_structure(data)
        self._data = data
        self._approved = False

    def _issues(self):
        data = self._data
        settings = data.get("plant", {})
        components = data.get("components", {})
        products = data.get("products", {})
        connections = data.get("connections", {})
        for field in ("name", "width", "height"):
            if field not in settings:
                yield Issue(f"plant.{field}", f"What is the plant {field}?")
        for key, fallback in (("length", "ft"), ("time", "s")):
            if key not in data.get("units", {}):
                yield Issue(f"units.{key}", f"Use {fallback} for {key} measurements?", "confirm")
        for key, fallback in (("clearance", "6 ft"), ("distance_method", "manhattan")):
            if key not in settings:
                yield Issue(f"plant.{key}", f"Default {key.replace('_', ' ')} is {fallback}.", "info")
        if not components:
            yield Issue("components", "Where are receiving, processing and shipping located?")
        for cid, item in components.items():
            kind = item.get("type")
            label = item.get("name", cid)
            prefix = f"components.{cid}"
            required = ["type", "position"]
            if kind and kind not in _MOBILE:
                required.extend(["width", "depth"])
            if ("mtbf" in item) != ("mttr" in item):
                missing = "mttr" if "mtbf" in item else "mtbf"
                yield Issue(f"{prefix}.{missing}", f"Provide {missing.upper()} for {label}.")
            if kind == "Source":
                if not data.get("production"):
                    required.append("arrivals")
                if products and not any(route[0] == cid for route in products.values()):
                    yield Issue("products", f"Which product starts at {label}?")
            if kind == "Combiner":
                required.append("output_product")
            if kind == "Separator" and ("outputs" in item) == ("output_products" in item):
                yield Issue(prefix, f"Specify either the output count or comma-separated output products at {label}.")
            if kind in ("Machine", "Combiner", "Separator", *PROFILES):
                if kind == "ManualStation" and not item.get("worker"):
                    yield Issue(f"{prefix}.worker", f"Who operates {label}?")
                for role in ("setup_worker", "repair_worker", "loader", "unloader", "technician", "cleaner"):
                    ref = item.get(role)
                    if (ref and components.get(ref, {}).get("type") != "Worker"
                            and (role == "setup_worker" or ref not in data.get("pools", {}))):
                        yield Issue(f"{prefix}.{role}", f"Check the {role} assignment at {label}.")
                required.append("processing_time")
                if "capacity" not in item:
                    yield Issue(f"{prefix}.capacity", f"Can {label} process one part at a time?", "confirm")
                if "worker" in item and item["worker"] not in data.get("pools", {}) and components.get(item["worker"], {}).get("type") != "Worker":
                    yield Issue(f"{prefix}.worker", f"Which registered worker operates {label}?")
            if kind and issubclass(_TYPES[kind], Staffing):
                mode = item.get("operating_mode", _TYPES[kind].operating_mode)
                for role in CREW_ROLES:
                    if role in item and components.get(item[role], {}).get("type") != "Worker":
                        yield Issue(f"{prefix}.{role}", f"Which Worker is the {role.replace('_', ' ')} for {label}?")
                if mode == "manual" and kind == "VerticalLift" and not item.get("operator"):
                    yield Issue(f"{prefix}.operator", f"Who operates {label}? Enter a Worker ID.")
                if mode == "semi_automatic" and not (item.get("loading_worker") or item.get("unloading_worker")):
                    yield Issue(prefix, f"Who loads or unloads {label}? Assign a worker and handling time in the editor.")
            if kind in _MOBILE and "speed" not in item:
                yield Issue(f"{prefix}.speed", f"Use the default speed for {label} "
                            f"({_TYPES[kind].speed} ft/s)?", "confirm")
            for key in required:
                if key not in item:
                    field = {"arrivals": "interval between arrivals", "position": "lower-left position"}.get(
                        key, key.replace("_", " "))
                    yield Issue(f"{prefix}.{key}", f"What is the {field} for {label}?")

        if not products:
            yield Issue("products", "Which product routes connect receiving to shipping?")
        edges = set()
        routes = []
        for name, route in products.items():
            kinds = [components.get(cid, {}).get("type") for cid in route]
            if (kinds[0] not in {"Source", "Combiner", "Separator"} or kinds[-1] not in {"Sink", "Combiner", "Separator"}
                    or any(kind not in {"Machine", "Separator", "Buffer", *FIXED, *PROFILES} for kind in kinds[1:-1])):
                yield Issue(f"products.{name}", f"Check {name}'s route {route}. Use a source or combiner, "
                            "known machines or buffers, and a final sink or combiner.")
                continue
            routes.extend(zip(route, route[1:]))
        production = data.get("production", {})
        ids = {item.get("name", cid): cid for cid, item in components.items()}
        stores = {(r.get("sku"), r.get("location")): ids.get(r.get("storage"))
                  for r in production.get("inventory", [])}
        for transfer in production.get("transfers", []):
            pair = tuple(stores.get((transfer.get("sku"), transfer.get(k)))
                         for k in ("source", "destination"))
            if all(pair):
                routes.append(pair)
            else:
                yield Issue("production.transfers", "Which two storage components serve this SKU transfer?")
        for origin, destination in routes:
            edge = f"{origin}>{destination}"
            if edge in edges:
                continue
            edges.add(edge)
            handler = connections.get(edge)
            mobile, _, driver = (handler or "").partition("+")
            members = data.get("pools", {}).get(mobile, [mobile])
            def needs_driver(member):
                spec = components.get(member, {})
                mode = spec.get("operating_mode", "manual" if spec.get("type") in DRIVEN else "automatic")
                return mode == "manual" and not spec.get("operator")
            if (any(needs_driver(m) for m in members)
                    and components.get(driver, {}).get("type") != "Worker"):
                yield Issue(f"connections.{edge}", f"Who drives {mobile} from {origin} to "
                            f"{destination}? Assign a Worker using {mobile}+workerID.")
            elif (handler != "direct" and mobile not in data.get("pools", {}) and
                    components.get(mobile, {}).get("type") not in _MOBILE):
                yield Issue(f"connections.{edge}", f"How does material move from {origin} to "
                            f"{destination}? Choose a worker, vehicle, pool or direct handoff.")
        for edge in connections:
            if edge not in edges:
                yield Issue(f"connections.{edge}", f"Remove unused connection {edge} or correct the route.")
        for path, origin in data.get("provenance", {}).items():
            value = data
            for key in path.split("."):
                value = value.get(key) if isinstance(value, dict) else None
            if value is None:
                yield Issue(path, f"Missing value for recorded field {path}.")
            elif origin in ("default", "inferred"):
                yield Issue(path, f"Confirm {origin} value for {path} ({value})?", "confirm")

    def _compile(self) -> Plant:
        data = self._data
        units = data.get("units", {})
        length = 1 / 0.3048 if units.get("length") == "m" else 1
        time = 60 if units.get("time") == "min" else 1
        settings = dict(data["plant"])
        hours = settings.pop("daily_hours", 24)
        if hours < 24:
            settings["shift_schedule"] = ShiftSchedule([(0, hours * 3600)], preempt=True)
        if "conwip_limit" in settings:
            settings["conwip_limit"] = int(settings["conwip_limit"])
        for key in ("width", "height", "clearance"):
            if key in settings:
                settings[key] *= length
        plan = ProductionPlan.from_records(data["production"]) if data.get("production") else None
        plant = Plant(**settings, production_plan=plan)
        objects = {}
        for cid, record in data["components"].items():
            params = dict(record)
            cls = _TYPES[params.pop("type")]
            params.setdefault("name", cid)
            if issubclass(cls, (Machine, Worker)):
                configure(record["type"], params, data["components"], plant.operations, length, time)
            if cls is Separator and "output_products" in params:
                params["outputs"] = [name.strip() for name in params.pop("output_products").split(",")]
            elif cls is Separator:
                params["outputs"] = int(params.get("outputs", 2))
            if cls is Combiner:
                params["recipe"] = plan.bom.get(params["output_product"], {}) if plan else {}
            params["position"] = tuple(v * length for v in params["position"])
            # JSON Schema accepts whole-valued floats for integer fields.
            for key in ("capacity", "batch_size"):
                if key in params:
                    params[key] = int(params[key])
            for key, factor in (("width", length), ("depth", length), ("speed", length / time),
                                ("arrivals", time), ("processing_time", time),
                                ("length", length), ("reach", length), ("store_time", time),
                                ("retrieve_time", time), ("dwell_time", time), ("load_time", time),
                                ("unload_time", time), ("mtbf", time), ("mttr", time)):
                if key in params:
                    params[key] *= factor
            if "mtbf" in params:
                params["failure_profile"] = FailureProfile(params.pop("mtbf"), params.pop("mttr"))
            if "tool_wear_rate" in params:
                params["processing_rule"] = ToolWear(params.pop("tool_wear_rate"))
            if "skills" in params and params["skills"] != "all":
                params["skills"] = [skill.strip() for skill in params["skills"].split(",") if skill.strip()]
            for role in CREW_ROLES:
                params.pop(role, None)
            params.pop("worker", None)
            objects[cid] = cls(**params)
            plant.add(objects[cid])
        for name, members in data.get("pools", {}).items():
            if name in objects or any(not isinstance(objects.get(m), (Worker, AGV, Forklift)) for m in members):
                raise PlantConfigurationError(f"Check pool {name} and member IDs.")
            objects[name] = ResourcePool(name, [objects[m] for m in members])
            plant.add(objects[name])
        for cid, record in data["components"].items():
            for role in CREW_ROLES:
                if role in record:
                    setattr(objects[cid], role, objects[record[role]])
            if "setup_worker" in record:
                objects[cid].setup_worker = objects[record["setup_worker"]]
            if "repair_worker" in record:
                objects[cid].failure_profile.repair_worker = objects[record["repair_worker"]]
            if "worker" in record:
                pool = objects[record["worker"]]
                if isinstance(pool, ResourcePool) and not all(isinstance(r, Worker) for r in pool.resources):
                    raise PlantConfigurationError("Only worker pools can operate machines.")
                objects[cid].worker = objects[record["worker"]]
        for name, route in data["products"].items():
            plant.add(Product(name, [objects[cid] for cid in route]))
        for edge, handler in data["connections"].items():
            start, end = edge.split(">")
            mobile, _, driver = handler.partition("+")
            resource = objects.get(mobile)
            pool = resource if isinstance(resource, ResourcePool) else None
            needs_driver = any(isinstance(m, Staffing) and m.operating_mode == "manual" and not m.operator
                               for m in (pool.resources if pool else [resource]))
            if needs_driver != bool(driver) or (driver and not isinstance(objects.get(driver), Worker)):
                raise PlantConfigurationError(f"Check operator for {edge}. Use vehicle+worker for driver-operated equipment.")
            plant.connect(objects[start], objects[end], direct=handler == "direct", pool=pool,
                          worker=resource if isinstance(resource, Worker) else objects.get(driver),
                          transporter=resource if isinstance(resource, (AGV, Forklift)) else None)
        plant.validate()
        return plant

    def review(self) -> Review:
        issues = list(self._issues())
        if not any(issue.level == "blocking" for issue in issues):
            try:
                self._compile()
            except PlantConfigurationError as exc:
                issues.append(Issue("plant", str(exc)))
        return Review(tuple(issues))

    def _validated(self):
        blockers = [issue for issue in self._issues() if issue.level == "blocking"]
        if blockers:
            raise PlantConfigurationError(blockers[0].message)
        return self._compile()

    def preview(self):
        """Return the simulator's layout figure and axes before approval."""
        return self._validated().visualize()

    def approve(self):
        """Accept the reviewed model and its estimates for this revision."""
        self._validated()
        self._approved = True

    def build(self) -> Plant:
        if not self._approved:
            raise PlantConfigurationError("Review and approve the current draft before building.")
        return self._validated()
