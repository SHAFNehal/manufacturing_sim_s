"""Plant configuration, validation, execution, copying, and persistence."""

from __future__ import annotations

import copy
import json
import math
import warnings
from pathlib import Path
from typing import Any, Iterable

from .components import (
    AGV,
    Buffer,
    Forklift,
    Machine,
    MobileResource,
    PhysicalComponent,
    Product,
    Sink,
    Source,
    Worker,
)
from .exceptions import (
    LayoutError,
    PlantConfigurationError,
    ResourceAssignmentError,
    RoutingError,
    SkillError,
)
from .routing import Connection, RouteDecision


class Plant:
    """A physical manufacturing system and its simulation configuration.

    Parameters use feet for dimensions and seconds for simulation time. The
    default distance is Manhattan and the default clearance is six feet.
    """

    def __init__(
        self,
        name: str,
        width: float,
        height: float,
        distance_method: str = "manhattan",
        clearance: float = 6.0,
        output_dir: str | Path = "outputs",
    ) -> None:
        self.name = str(name)
        self.width = float(width)
        self.height = float(height)
        self.distance_method = distance_method.casefold()
        self.clearance = float(clearance)
        self.output_dir = Path(output_dir)
        self.components: list[PhysicalComponent] = []
        self.products: list[Product] = []
        self.connections: list[Connection] = []
        self.last_result: Any = None
        if self.width <= 0 or self.height <= 0:
            raise PlantConfigurationError("Plant width and height must be greater than zero feet.")
        if self.clearance < 0:
            raise PlantConfigurationError("Plant clearance cannot be negative.")
        if self.distance_method not in {"manhattan", "euclidean"}:
            raise PlantConfigurationError("distance_method must be 'manhattan' or 'euclidean'.")

    def add(self, *objects: Any) -> Plant:
        """Add components or Products and return this Plant for convenient chaining."""
        for obj in objects:
            if isinstance(obj, (list, tuple, set)):
                self.add(*obj)
            elif isinstance(obj, Product):
                if obj not in self.products:
                    self.products.append(obj)
            elif isinstance(obj, PhysicalComponent):
                if obj not in self.components:
                    self.components.append(obj)
            else:
                raise PlantConfigurationError(
                    f"Cannot add {type(obj).__name__}; add a plant component or Product."
                )
        return self

    def connect(
        self,
        origin: PhysicalComponent,
        destination: PhysicalComponent,
        *,
        worker: Worker | None = None,
        transporter: Forklift | AGV | None = None,
        name: str | None = None,
    ) -> Connection:
        """Assign how material moves from ``origin`` to ``destination``."""
        connection = Connection(origin, destination, worker, transporter, name)
        self.connections.append(connection)
        for item in (origin, destination, worker, transporter):
            if isinstance(item, PhysicalComponent):
                self.add(item)
        return connection

    def distance(
        self,
        a: PhysicalComponent | tuple[float, float],
        b: PhysicalComponent | tuple[float, float],
    ) -> float:
        """Calculate center-to-center distance using the configured model."""
        p1 = a.center if isinstance(a, PhysicalComponent) else a
        p2 = b.center if isinstance(b, PhysicalComponent) else b
        dx, dy = abs(p2[0] - p1[0]), abs(p2[1] - p1[1])
        return dx + dy if self.distance_method == "manhattan" else math.hypot(dx, dy)

    def move(self, component: PhysicalComponent, position: tuple[float, float]) -> PhysicalComponent:
        """Move a component and return the corresponding object in this Plant.

        A component from the original Plant may be passed to a copied scenario;
        its same-name, same-type counterpart is selected automatically.
        """
        target = component
        if target not in self.components:
            matches = [
                item for item in self.components
                if type(item) is type(component) and item.name == component.name
            ]
            if len(matches) != 1:
                raise PlantConfigurationError(f"{component.name!r} is not uniquely present in {self.name}.")
            target = matches[0]
        target.position = (float(position[0]), float(position[1]))
        return target

    def copy(self) -> Plant:
        """Return an independent scenario copy without transient run state."""
        memo = {id(self.last_result): None} if self.last_result is not None else None
        clone = copy.deepcopy(self, memo)
        clone.last_result = None
        return clone

    def _stationary_components(self) -> list[PhysicalComponent]:
        return [item for item in self.components if item.is_stationary]

    @staticmethod
    def _rectangle_gap(a: PhysicalComponent, b: PhysicalComponent) -> float:
        ax1, ay1 = a.position
        ax2, ay2 = ax1 + a.width, ay1 + a.depth
        bx1, by1 = b.position
        bx2, by2 = bx1 + b.width, by1 + b.depth
        dx = max(bx1 - ax2, ax1 - bx2, 0.0)
        dy = max(by1 - ay2, ay1 - by2, 0.0)
        return math.hypot(dx, dy)

    def _validate_layout(self) -> None:
        for item in self.components:
            x, y = item.position
            if item.width <= 0 or item.depth <= 0:
                raise LayoutError(
                    f"LayoutError: {item.name} has invalid dimensions {item.width} x {item.depth}. "
                    "Use positive width and depth values in feet."
                )
            if x < 0 or y < 0 or x + item.width > self.width or y + item.depth > self.height:
                raise LayoutError(
                    f"LayoutError: {item.name} occupies x={x:g}..{x + item.width:g}, "
                    f"y={y:g}..{y + item.depth:g}, outside Plant {self.name} "
                    f"(0..{self.width:g}, 0..{self.height:g}). Move or resize the component."
                )
        stationary = self._stationary_components()
        for index, first in enumerate(stationary):
            for second in stationary[index + 1 :]:
                gap = self._rectangle_gap(first, second)
                if gap < self.clearance:
                    raise LayoutError(
                        f"LayoutError: {second.name} is {gap:.2f} ft from {first.name} and violates "
                        f"the minimum {self.clearance:g}-ft clearance. Move or resize either component."
                    )

    def _possible_edges(self, product: Product) -> list[tuple[PhysicalComponent, PhysicalComponent]]:
        edges: list[tuple[PhysicalComponent, PhysicalComponent]] = []
        previous: PhysicalComponent | None = None
        after_decision = False
        for item in product.route:
            if isinstance(item, PhysicalComponent):
                if after_decision:
                    continue
                if previous is not None:
                    edges.append((previous, item))
                previous = item
            elif isinstance(item, RouteDecision):
                if previous is None:
                    raise RoutingError(f"Product {product.name} starts with a routing decision, not a Source.")
                edges.extend((previous, destination) for destination in item.destinations())
                continuations = getattr(item, "continuations", None) or {}
                edges.extend((origin, destination) for origin, destination in continuations.items())
                for start in dict.fromkeys(continuations.values()):
                    try:
                        tail_index = product.route.index(start)
                    except ValueError:
                        continue
                    tail_previous = start
                    for tail_item in product.route[tail_index + 1 :]:
                        if isinstance(tail_item, PhysicalComponent):
                            edges.append((tail_previous, tail_item))
                            tail_previous = tail_item
                        else:
                            break
                previous = None
                after_decision = True
            else:
                raise RoutingError(
                    f"Product {product.name} route contains unsupported {type(item).__name__}."
                )
        return list(dict.fromkeys(edges))

    def connection(self, origin: PhysicalComponent, destination: PhysicalComponent) -> Connection | None:
        """Return the configured directed transport connection, if one exists."""
        return next(
            (c for c in self.connections if c.origin is origin and c.destination is destination),
            None,
        )

    def validate(self) -> str:
        """Validate layout, routes, assignments, and skills; return a summary."""
        if not self.components:
            raise PlantConfigurationError("Plant has no components. Add a Source, Machine, and Sink.")
        self._validate_layout()
        names = [item.name for item in self.components]
        if len(names) != len(set(names)):
            raise PlantConfigurationError("Component names must be unique within a Plant.")
        if not self.products:
            raise PlantConfigurationError("Plant has no Products. Add a Product with plant.add(product).")
        product_names = [product.name for product in self.products]
        if len(product_names) != len(set(product_names)):
            raise PlantConfigurationError("Product names must be unique within a Plant.")
        component_set = set(self.components)
        required_edges: set[tuple[PhysicalComponent, PhysicalComponent]] = set()
        for product in self.products:
            physical = [item for item in product.route if isinstance(item, PhysicalComponent)]
            if not physical or not isinstance(physical[0], Source):
                raise RoutingError(f"Product {product.name} route must begin at a Source.")
            if not any(isinstance(item, Sink) for item in physical):
                raise RoutingError(f"Product {product.name} route must lead to a Sink.")
            missing = [item.name for item in physical if item not in component_set]
            if missing:
                raise RoutingError(
                    f"Product {product.name} uses components not added to Plant: {', '.join(missing)}."
                )
            for machine in (item for item in physical if isinstance(item, Machine)):
                if machine.processing_times and product.name not in machine.processing_times:
                    raise PlantConfigurationError(
                        f"Machine {machine.name} has no processing time for Product {product.name!r}. "
                        "Add it to processing_times or remove the Machine from that Product route."
                    )
            required_edges.update(self._possible_edges(product))
        configured_products = set(product_names)
        for source in (item for item in self.components if isinstance(item, Source)):
            references: list[Any] = []
            if source.products is not None:
                if isinstance(source.products, (Product, str)):
                    references.append(source.products)
                elif isinstance(source.products, dict):
                    references.extend(source.products)
                else:
                    references.extend(source.products)
            if source.product_mix:
                references.extend(source.product_mix)
            missing_products = sorted(
                {
                    item.name if isinstance(item, Product) else str(item)
                    for item in references
                    if (item.name if isinstance(item, Product) else str(item))
                    not in configured_products
                }
            )
            if missing_products:
                raise PlantConfigurationError(
                    f"Source {source.name} references Products not added to Plant: "
                    f"{', '.join(missing_products)}."
                )
        for origin, destination in required_edges:
            if origin is destination:
                continue
            connection = self.connection(origin, destination)
            if connection is None:
                raise RoutingError(
                    f"RoutingError: Product flow requires {origin.name} -> {destination.name}, "
                    "but no connection exists. Use plant.connect(...) with a Worker or AGV."
                )
            if connection.transporter is None and connection.worker is None:
                raise ResourceAssignmentError(
                    f"Connection {connection.name} requires movement but has no Worker or autonomous transporter."
                )
            if isinstance(connection.transporter, Forklift) and connection.worker is None:
                raise ResourceAssignmentError(
                    f"Connection {connection.name} uses Forklift {connection.transporter.name}, "
                    "which requires an assigned Worker."
                )
            if isinstance(connection.transporter, AGV) and connection.worker is not None:
                warnings.warn(
                    f"{connection.transporter.name} is autonomous; assigned Worker "
                    f"{connection.worker.name} will not be used.", stacklevel=2
                )
            if connection.worker and not connection.worker.has_skill("transport"):
                raise SkillError(
                    f"SkillError: Worker {connection.worker.name} is assigned to {connection.name} "
                    "but lacks the 'transport' skill. Add it or assign another Worker."
                )
        for machine in (item for item in self.components if isinstance(item, Machine)):
            for worker in machine.workers:
                if worker not in component_set:
                    raise ResourceAssignmentError(
                        f"Machine {machine.name} uses Worker {worker.name}, but that Worker was not "
                        "added to the Plant. Use plant.add(worker)."
                    )
                skill = machine.required_skill
                if skill and not worker.has_skill(skill):
                    raise SkillError(
                        f"SkillError: Worker {worker.name} cannot operate {machine.name}; "
                        f"add skill {skill!r} or assign another Worker."
                    )
            incoming = any(destination is machine for _, destination in required_edges)
            if not incoming:
                warnings.warn(
                    f"{machine.name} has no incoming Product route and will never receive material.",
                    stacklevel=2,
                )
        return (
            "Plant validation passed.\n\n"
            f"{len(self.components)} components\n"
            f"{len(self.products)} products\n"
            f"{len(self.connections)} material-flow connections\n"
            "No layout conflicts found."
        )

    def run(
        self,
        duration: float = 28_800,
        *,
        seed: int | None = None,
        event_log: bool = False,
    ) -> Any:
        """Run one experiment and drain all WIP after the arrival cutoff."""
        self.validate()
        if duration <= 0:
            raise PlantConfigurationError("Simulation duration must be greater than zero seconds.")
        from .engine import SimulationEngine

        self.last_result = SimulationEngine(self, float(duration), seed, event_log).run()
        return self.last_result

    def run_replications(
        self,
        replications: int = 3,
        *,
        duration: float = 28_800,
        seed: int | None = None,
        event_log: bool = False,
    ) -> Any:
        """Run independent replications with deterministic derived seeds."""
        if replications < 2:
            raise PlantConfigurationError("run_replications requires at least two replications.")
        from .results import ReplicationResult

        base = seed
        results = [
            self.run(
                duration=duration,
                seed=None if base is None else int(base) + index,
                event_log=event_log,
            )
            for index in range(replications)
        ]
        return ReplicationResult(results)

    def report(self) -> Any:
        """Print and return the latest run's headline KPI DataFrame."""
        if self.last_result is None:
            raise PlantConfigurationError("Run the Plant before requesting a report.")
        return self.last_result.report()

    def visualize(self, product: str | Product | None = None, **kwargs: Any) -> Any:
        """Draw the static plant layout and process-routing arrows."""
        from .visualization import visualize_plant

        return visualize_plant(self, product=product, **kwargs)

    def animate(self, **kwargs: Any) -> Any:
        """Display and export an MP4 and GIF animation of the latest run."""
        if self.last_result is None:
            self.run()
        return self.last_result.animate(**kwargs)

    def save_config(self, path: str | Path) -> Path:
        """Save the complete reusable Plant configuration as JSON."""
        from .configuration import plant_to_config

        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(plant_to_config(self), indent=2), encoding="utf-8")
        return target

    @classmethod
    def load_config(cls, path: str | Path) -> Plant:
        """Load and validate a Plant saved by :meth:`save_config`."""
        from .configuration import plant_from_config

        plant = plant_from_config(json.loads(Path(path).read_text(encoding="utf-8")))
        plant.validate()
        return plant
