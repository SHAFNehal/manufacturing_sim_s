"""JSON serialization for reusable Plant configurations."""

from __future__ import annotations

from dataclasses import asdict
from .handling import ASRS, FIXED, VEHICLES, VerticalLift
from .equipment import PROFILES, MachineCycle
from .operations import Operations
from .planning import ProductionPlan, encode_schedule, decode_schedule
from .components import Combiner, Separator, ResourcePool, Conveyor, Staffing, CREW_ROLES
from .policies import KanbanLoop, ShiftSchedule
from typing import Any, Mapping

from .components import AGV, Buffer, Forklift, Machine, Product, Sink, Source, Worker
from .distributions import Distribution, distribution_from_config
from .exceptions import PlantConfigurationError
from .extensions import ToolWear
from .plant import Plant
from .routing import ConditionalRoute, ProbabilisticRoute, ReworkRoute, RouteDecision, ScrapRoute


def plant_to_config(plant: Plant) -> dict[str, Any]:
    """Convert a Plant to a JSON-compatible dictionary."""
    if getattr(plant, "extension_hooks", None):
        raise PlantConfigurationError("Export the complete project to retain its local add-ons.")
    components = [_component_config(item) for item in plant.components]
    products = [
        {
            "name": product.name,
            "attributes": dict(product.attributes),
            "priority": product.priority, "due_time_offset": product.due_time_offset,
            "route": [_route_item_config(item) for item in product.route],
        }
        for product in plant.products
    ]
    connections = [
        {
            "direct": item.direct,
            "pool": item.pool.name if item.pool else None,
            "origin": item.origin.name,
            "destination": item.destination.name,
            "worker": item.worker.name if item.worker else None,
            "transporter": item.transporter.name if item.transporter else None,
            "name": item.name,
        }
        for item in plant.connections
    ]
    advanced = plant.production_plan is not None or plant.pools or any(
        isinstance(c, (Combiner, Separator, Conveyor)) or getattr(c, "arrival_plan", None) for c in plant.components)
    return {
        **({"production_plan": plant.production_plan.to_dict()} if plant.production_plan else {}),
        "aisles": plant.aisles,
        "pools": [dict(name=p.name, resources=[r.name for r in p.resources], dispatch_rule=p.dispatch_rule)
                  for p in plant.pools],
        "schema_version": 4 if advanced else 3 if plant.shift_schedule or any("processing_rule" in c for c in components) else 2,
        "operations": asdict(plant.operations),
        "kanban": [[k.upstream.name, k.downstream.name, k.cards, k.name] for k in plant.kanban_loops],
        "plant": {
            "name": plant.name,
            "width": plant.width,
            "height": plant.height,
            "distance_method": plant.distance_method,
            "clearance": plant.clearance,
            "conwip_limit": plant.conwip_limit,
            "output_dir": str(plant.output_dir),
            **({"shift_schedule": asdict(plant.shift_schedule)} if plant.shift_schedule else {}),
        },
        "components": components,
        "products": products,
        "connections": connections,
    }


def plant_from_config(data: Mapping[str, Any]) -> Plant:
    """Recreate a Plant from :func:`plant_to_config` data."""
    if data.get("schema_version") not in (1, 2, 3, 4):
        raise PlantConfigurationError("Unsupported or missing JSON configuration schema_version.")
    settings = dict(data["plant"])
    if "shift_schedule" in settings:
        settings["shift_schedule"] = ShiftSchedule(**settings["shift_schedule"])
    plant = Plant(**settings)
    for start, end in data.get("aisles", []):
        plant.add_aisle(start, end)
    if "production_plan" in data:
        plant.production_plan = ProductionPlan(**data["production_plan"])
    records = list(data.get("components", []))
    by_name: dict[str, Any] = {}
    deferred: list[tuple[Any, dict[str, Any]]] = []
    # Resolve references below so seeded runs retain the original component order.
    for record in records:
        component, references = _component_from_config(record)
        if component.name in by_name:
            raise PlantConfigurationError(f"Duplicate component name {component.name!r} in JSON.")
        by_name[component.name] = component
        plant.add(component)
        deferred.append((component, references))
    pools = {}
    for spec in data.get("pools", []):
        pool = ResourcePool(spec["name"], [by_name[n] for n in spec["resources"]], spec["dispatch_rule"])
        plant.add(pool)
        pools[pool.name] = pool
    for component, references in deferred:
        for role in CREW_ROLES:
            if role in references:
                worker = by_name.get(references[role])
                if not isinstance(worker, Worker):
                    raise PlantConfigurationError(f"Invalid {role} for {component.name}.")
                setattr(component, role, worker)
        if isinstance(component, (Machine, Conveyor)):
            if references.get("setup_worker"):
                component.setup_worker = by_name[references["setup_worker"]]
            if references.get("repair_pool"):
                component.failure_profile.repair_worker = pools[references["repair_pool"]]
            if references.get("repair_workers"):
                crew = [by_name[n] for n in references["repair_workers"]]
                component.failure_profile.repair_worker = crew[0] if len(crew) == 1 else crew
        if isinstance(component, Machine):
            names = references.get("workers", [])
            workers = [by_name[name] for name in names]
            component.worker = pools[references["worker_pool"]] if references.get("worker_pool") else workers[0] if len(workers) == 1 else workers or None

    products: dict[str, Product] = {}
    for record in data.get("products", []):
        route = [_route_item_from_config(item, by_name) for item in record["route"]]
        product = Product(record["name"], route, attributes=record.get("attributes", {}),
                          priority=record.get("priority", 0), due_time_offset=record.get("due_time_offset"))
        products[product.name] = product
        plant.add(product)
    for component, references in deferred:
        if isinstance(component, Source):
            product_spec = references.get("products")
            if isinstance(product_spec, Mapping):
                component.products = {
                    products[name]: float(weight) for name, weight in product_spec.items()
                }
            elif product_spec:
                component.products = [products[name] for name in product_spec]
            mix = references.get("product_mix")
            if mix:
                component.product_mix = {products[name]: weight for name, weight in mix.items()}
    for record in data.get("connections", []):
        plant.connect(
            by_name[record["origin"]],
            by_name[record["destination"]],
            worker=by_name.get(record.get("worker")),
            transporter=by_name.get(record.get("transporter")),
            pool=pools[record["pool"]] if record.get("pool") else None,
            direct=record.get("direct", False),
            name=record.get("name"),
        )
    plant.operations = Operations.from_dict(data.get("operations", {}))
    for a, b, n, name in data.get("kanban", []):
        plant.add(KanbanLoop(by_name[a], by_name[b], n, name))
    return plant


def _base(component: Any) -> dict[str, Any]:
    return {
        "type": type(component).__name__,
        "name": component.name,
        "position": list(component.position),
        "width": component.width,
        "depth": component.depth,
    }


def _component_config(component: Any) -> dict[str, Any]:
    data = _base(component)
    if isinstance(component, Staffing):
        data.update(operating_mode=component.operating_mode, operator_skill=component.operator_skill)
        for role in CREW_ROLES:
            worker = getattr(component, role)
            if worker:
                data[role] = worker.name
        if isinstance(component, VerticalLift):
            data.update(load_time=component.load_time, unload_time=component.unload_time)
    if isinstance(component, (Worker, Machine)) and component.shift_schedule:
        data["shift_schedule"] = asdict(component.shift_schedule)
    if isinstance(component, Machine):
        if component.cycle != MachineCycle():
            data["cycle"] = asdict(component.cycle)
        if component.equipment:
            data["equipment"] = dict(kind=type(component.equipment).__name__, **asdict(component.equipment))
        if component.setup_times:
            data["setup_times"] = [[a, b, value.to_config()] for (a,b), value in component.setup_times.items()]
        if component.setup_worker:
            data["setup_worker"] = component.setup_worker.name
    if isinstance(component, (Machine, Conveyor)):
        if component.failure_profile:
            profile = component.failure_profile
            data["failure_profile"] = dict(mtbf=profile.mtbf.to_config(), mttr=profile.mttr.to_config(),
                                           mode=profile.mode, preempt=profile.preempt,
                                           required_skill=profile.required_skill)
            if profile.repair_worker:
                team = profile.repair_worker
                if isinstance(team, ResourcePool):
                    data["repair_pool"] = team.name
                else:
                    data["repair_workers"] = [w.name for w in ([team] if isinstance(team, Worker) else team)]
    if isinstance(component, Worker):
        data.update(speed=component.speed, skills=component.skills)
    elif isinstance(component, (Forklift, AGV)):
        if VEHICLES.get(type(component).__name__) is not type(component):
            raise PlantConfigurationError("Custom carriers require the Python model.")
        data.update(speed=component.speed, capacity=component.capacity, dwell_time=component.dwell_time,
                    load_time=component.load_time, unload_time=component.unload_time,
                    home_position=component.home_position, return_to_home_after=component.return_to_home_after)
        for key in ("axis", "reach"):
            if hasattr(component, key):
                data[key] = getattr(component, key)
    elif isinstance(component, Source):
        if component.arrival_plan:
            data["arrival_plan"] = encode_schedule(component.arrival_plan)
        data.update(
            arrivals=component.arrivals.to_config(),
            batch_size=component.batch_size,
            products=_product_names(component.products),
            product_mix={
                (key.name if isinstance(key, Product) else str(key)): value
                for key, value in (component.product_mix or {}).items()
            }
            or None,
        )
    elif isinstance(component, Machine):
        if isinstance(component, Separator):
            data["outputs"] = component.outputs if isinstance(component.outputs, int) else [
                getattr(item, "name", item) for item in component.outputs]
        if isinstance(component, Combiner):
            data.update(recipe=dict(component.recipe), output_product=getattr(component.output_product, "name", component.output_product))
        if isinstance(component.worker, ResourcePool):
            data["worker_pool"] = component.worker.name
        if component.processing_rule is not None:
            if type(component.processing_rule) is not ToolWear:
                raise PlantConfigurationError(f"Cannot serialize custom processing rule on {component.name}.")
            data["processing_rule"] = {"type": "ToolWear", "rate": component.processing_rule.rate}
        data.update(
            processing_time=component.processing_time.to_config()
            if isinstance(component.processing_time, Distribution)
            else None,
            processing_times={
                key: value.to_config() for key, value in (component.processing_times or {}).items()
            }
            or None,
            workers=[worker.name for worker in component.workers],
            queue_discipline=component.queue_discipline,
            required_skill=component.required_skill,
            capacity=component.capacity,
        )
    elif isinstance(component, Conveyor):
        data.update(speed=component.speed, length=component.length, capacity=component.capacity,
                    accumulating=component.accumulating)
    elif isinstance(component, ASRS):
        data.update(capacity=component.capacity, store_time=component.store_time, retrieve_time=component.retrieve_time)
    elif isinstance(component, Buffer):
        data["capacity"] = component.capacity
    return data


def _component_from_config(record: Mapping[str, Any]) -> tuple[Any, dict[str, Any]]:
    data = dict(record)
    kind = data.pop("type")
    references: dict[str, Any] = {}
    if "shift_schedule" in data:
        data["shift_schedule"] = ShiftSchedule(**data["shift_schedule"])
    if kind == "Worker":
        return Worker(**data), references
    if kind in VEHICLES or kind == "VerticalLift":
        for role in CREW_ROLES:
            if role in data:
                references[role] = data.pop(role)
        if kind == "OverheadCrane":
            # Before operating modes were recorded all saved cranes were autonomous.
            data.setdefault("operating_mode", "automatic")
    if kind in VEHICLES:
        return VEHICLES[kind](**data), references
    if kind in FIXED or kind in ("Machine", "Combiner", "Separator"):
        from .policies import FailureProfile
        for key in ("repair_workers", "repair_pool"):
            references[key] = data.pop(key, None)
        if "failure_profile" in data:
            profile = dict(data["failure_profile"])
            for key in ("mtbf", "mttr"):
                profile[key] = distribution_from_config(profile[key])
            data["failure_profile"] = FailureProfile(**profile)
    if kind in FIXED:
        return FIXED[kind](**data), references
    if kind == "Source":
        if "arrival_plan" in data:
            data["arrival_plan"] = decode_schedule(data["arrival_plan"])
        references["products"] = data.pop("products", None)
        references["product_mix"] = data.pop("product_mix", None)
        data["arrivals"] = distribution_from_config(data["arrivals"])
        return Source(**data), references
    if kind in ("Machine", "Combiner", "Separator"):
        try:
            if "cycle" in data:
                data["cycle"] = MachineCycle(**data["cycle"])
            if "equipment" in data:
                spec = dict(data["equipment"])
                data["equipment"] = PROFILES[spec.pop("kind")](**spec)
        except (KeyError, TypeError, ValueError) as exc:
            raise PlantConfigurationError("Invalid machine equipment configuration.") from exc
        if "setup_times" in data:
            data["setup_times"] = {(a, b): distribution_from_config(v) for a, b, v in data["setup_times"]}
        references["setup_worker"] = data.pop("setup_worker", None)
        references["worker_pool"] = data.pop("worker_pool", None)
        if "processing_rule" in data:
            rule = data["processing_rule"]
            if not isinstance(rule, dict) or set(rule) != {"type", "rate"} or rule["type"] != "ToolWear":
                raise PlantConfigurationError("Unknown or malformed processing rule.")
            data["processing_rule"] = ToolWear(rule["rate"])
        references["workers"] = data.pop("workers", [])
        if data.get("processing_time"):
            data["processing_time"] = distribution_from_config(data["processing_time"])
        if data.get("processing_times"):
            data["processing_times"] = {
                name: distribution_from_config(value)
                for name, value in data["processing_times"].items()
            }
        return {"Machine": Machine, "Combiner": Combiner, "Separator": Separator}[kind](worker=None, **data), references
    if kind == "Buffer":
        return Buffer(**data), references
    if kind == "Sink":
        return Sink(**data), references
    raise PlantConfigurationError(f"Unknown component type {kind!r} in JSON.")


def _product_names(value: Any) -> list[str] | dict[str, float] | None:
    if value is None:
        return None
    if isinstance(value, Product):
        return [value.name]
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return {
            (item.name if isinstance(item, Product) else str(item)): float(weight)
            for item, weight in value.items()
        }
    return [item.name if isinstance(item, Product) else str(item) for item in value]


def _route_item_config(item: Any) -> dict[str, Any]:
    if not isinstance(item, RouteDecision):
        return {"type": "Component", "name": item.name}
    if isinstance(item, ConditionalRoute):
        return {
            "type": "ConditionalRoute",
            "attribute": item.attribute,
            "cases": [[key, value.name] for key, value in item.cases.items()],
            "default": item.default.name,
            "continuations": {
                key.name: value.name for key, value in (item.continuations or {}).items()
            },
        }
    if isinstance(item, ProbabilisticRoute):
        return {
            "type": "ProbabilisticRoute",
            "probabilities": {key.name: value for key, value in item.probabilities.items()},
            "continuations": {
                key.name: value.name for key, value in (item.continuations or {}).items()
            },
        }
    if isinstance(item, ReworkRoute):
        return {
            "type": "ReworkRoute",
            "target": item.target.name,
            "probability": item.probability,
            "next_component": item.next_component.name,
            "max_reworks": item.max_reworks,
            "key": item.key,
        }
    if isinstance(item, ScrapRoute):
        return {
            "type": "ScrapRoute",
            "probability": item.probability,
            "next_component": item.next_component.name,
            "reason": item.reason,
        }
    raise PlantConfigurationError(f"Cannot serialize route decision {type(item).__name__}.")


def _route_item_from_config(data: Mapping[str, Any], components: Mapping[str, Any]) -> Any:
    kind = data["type"]
    if kind == "Component":
        return components[data["name"]]
    if kind == "ConditionalRoute":
        return ConditionalRoute(
            data["attribute"],
            {key: components[value] for key, value in data["cases"]},
            components[data["default"]],
            {
                components[key]: components[value]
                for key, value in data.get("continuations", {}).items()
            }
            or None,
        )
    if kind == "ProbabilisticRoute":
        return ProbabilisticRoute(
            {components[name]: value for name, value in data["probabilities"].items()},
            {
                components[key]: components[value]
                for key, value in data.get("continuations", {}).items()
            }
            or None,
        )
    if kind == "ReworkRoute":
        return ReworkRoute(
            components[data["target"]],
            data["probability"],
            components[data["next_component"]],
            data["max_reworks"],
            data.get("key"),
        )
    if kind == "ScrapRoute":
        return ScrapRoute(
            data["probability"], components[data["next_component"]], data["reason"]
        )
    raise PlantConfigurationError(f"Unknown route item type {kind!r} in JSON.")
