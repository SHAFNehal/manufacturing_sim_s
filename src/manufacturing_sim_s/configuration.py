"""JSON serialization for reusable Plant configurations."""

from __future__ import annotations

from dataclasses import asdict
from .operations import Operations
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
            "origin": item.origin.name,
            "destination": item.destination.name,
            "worker": item.worker.name if item.worker else None,
            "transporter": item.transporter.name if item.transporter else None,
            "name": item.name,
        }
        for item in plant.connections
    ]
    return {
        "schema_version": 3 if plant.shift_schedule or any("processing_rule" in c for c in components) else 2,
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
    if data.get("schema_version") not in (1, 2, 3):
        raise PlantConfigurationError("Unsupported or missing JSON configuration schema_version.")
    settings = dict(data["plant"])
    if "shift_schedule" in settings:
        settings["shift_schedule"] = ShiftSchedule(**settings["shift_schedule"])
    plant = Plant(**settings)
    records = list(data.get("components", []))
    by_name: dict[str, Any] = {}
    deferred: list[tuple[Any, dict[str, Any]]] = []
    order = {"Worker": 0, "Forklift": 0, "AGV": 0, "Source": 1, "Buffer": 1, "Sink": 1, "Machine": 2}
    for record in sorted(records, key=lambda item: order.get(item.get("type", ""), 3)):
        component, references = _component_from_config(record)
        if component.name in by_name:
            raise PlantConfigurationError(f"Duplicate component name {component.name!r} in JSON.")
        by_name[component.name] = component
        plant.add(component)
        deferred.append((component, references))
    for component, references in deferred:
        if isinstance(component, Machine):
            names = references.get("workers", [])
            workers = [by_name[name] for name in names]
            component.worker = workers[0] if len(workers) == 1 else workers or None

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
    if isinstance(component, Worker):
        data.update(speed=component.speed, skills=component.skills)
    elif isinstance(component, (Forklift, AGV)):
        data.update(speed=component.speed, capacity=component.capacity)
    elif isinstance(component, Source):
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
    elif isinstance(component, Buffer):
        data["capacity"] = component.capacity
    return data


def _component_from_config(record: Mapping[str, Any]) -> tuple[Any, dict[str, Any]]:
    data = dict(record)
    kind = data.pop("type")
    references: dict[str, Any] = {}
    if kind == "Worker":
        return Worker(**data), references
    if kind == "Forklift":
        return Forklift(**data), references
    if kind == "AGV":
        return AGV(**data), references
    if kind == "Source":
        references["products"] = data.pop("products", None)
        references["product_mix"] = data.pop("product_mix", None)
        data["arrivals"] = distribution_from_config(data["arrivals"])
        return Source(**data), references
    if kind == "Machine":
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
        return Machine(worker=None, **data), references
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
