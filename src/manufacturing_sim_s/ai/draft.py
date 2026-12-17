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

from ..components import AGV, Buffer, Machine, Product, Sink, Source, Worker
from ..exceptions import PlantConfigurationError
from ..extensions import ToolWear
from ..plant import Plant
from ..policies import ShiftSchedule
from .schema import DRAFT_SCHEMA

_VALIDATOR = Draft202012Validator(DRAFT_SCHEMA)
_TYPES = {cls.__name__: cls for cls in (Source, Machine, Sink, Buffer, AGV, Worker)}
_MOBILE = {"AGV", "Worker"}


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

    def update(self, path: str, value, *, source="supplied"):
        """Set a field such as components.mill.processing_time. None clears it."""
        keys = path.split(".")
        if (keys[0] not in {"plant", "components", "products", "connections", "units"}
                or len(keys) not in ((2, 3) if keys[0] == "components" else (2,))):
            raise PlantConfigurationError(f"Invalid draft field {path!r}.")
        data = self.to_dict()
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
            if kind == "Source":
                required.append("arrivals")
                if products and not any(route[0] == cid for route in products.values()):
                    yield Issue("products", f"Which product starts at {label}?")
            if kind == "Machine":
                required.append("processing_time")
                if "capacity" not in item:
                    yield Issue(f"{prefix}.capacity", f"Can {label} process one part at a time?", "confirm")
                if "worker" in item and components.get(item["worker"], {}).get("type") != "Worker":
                    yield Issue(f"{prefix}.worker", f"Which registered worker operates {label}?")
            if kind in _MOBILE and "speed" not in item:
                yield Issue(f"{prefix}.speed", f"Use the default speed for {label} "
                            f"({4 if kind == 'Worker' else 6} ft/s)?", "confirm")
            for key in required:
                if key not in item:
                    field = {"arrivals": "interval between arrivals", "position": "lower-left position"}.get(
                        key, key.replace("_", " "))
                    yield Issue(f"{prefix}.{key}", f"What is the {field} for {label}?")

        if not products:
            yield Issue("products", "Which product routes connect receiving to shipping?")
        edges = set()
        for name, route in products.items():
            kinds = [components.get(cid, {}).get("type") for cid in route]
            if (kinds[0] != "Source" or kinds[-1] != "Sink"
                    or any(kind not in {"Machine", "Buffer"} for kind in kinds[1:-1])):
                yield Issue(f"products.{name}", f"Check {name}'s route {route}. Use a source, "
                            "known machines or buffers, and a final sink.")
                continue
            for origin, destination in zip(route, route[1:]):
                edge = f"{origin}>{destination}"
                if edge in edges:
                    continue
                edges.add(edge)
                handler = connections.get(edge)
                if handler != "direct" and components.get(handler, {}).get("type") not in _MOBILE:
                    yield Issue(f"connections.{edge}", f"How does material move from {origin} to "
                                f"{destination}? Choose a worker, AGV or direct handoff.")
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
        plant = Plant(**settings)
        objects = {}
        for cid, record in data["components"].items():
            params = dict(record)
            cls = _TYPES[params.pop("type")]
            params.setdefault("name", cid)
            params["position"] = tuple(v * length for v in params["position"])
            # JSON Schema accepts whole-valued floats for integer fields.
            for key in ("capacity", "batch_size"):
                if key in params:
                    params[key] = int(params[key])
            for key, factor in (("width", length), ("depth", length), ("speed", length / time),
                                ("arrivals", time), ("processing_time", time)):
                if key in params:
                    params[key] *= factor
            if "tool_wear_rate" in params:
                params["processing_rule"] = ToolWear(params.pop("tool_wear_rate"))
            params.pop("worker", None)
            objects[cid] = cls(**params)
            plant.add(objects[cid])
        for cid, record in data["components"].items():
            if "worker" in record:
                objects[cid].worker = objects[record["worker"]]
        for name, route in data["products"].items():
            plant.add(Product(name, [objects[cid] for cid in route]))
        for edge, handler in data["connections"].items():
            start, end = edge.split(">")
            resource = objects.get(handler)
            plant.connect(objects[start], objects[end], direct=handler == "direct",
                          worker=resource if isinstance(resource, Worker) else None,
                          transporter=resource if isinstance(resource, AGV) else None)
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
