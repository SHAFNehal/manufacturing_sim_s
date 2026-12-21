"""Plant configuration, validation, execution, copying, and persistence."""

from __future__ import annotations

import copy
import json
import math
import warnings
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any, Iterable

from .components import (
    AGV,
    CREW_ROLES,
    Staffing,
    Buffer,
    Combiner,
    Conveyor,
    Forklift,
    Machine,
    MobileResource,
    PhysicalComponent,
    Product,
    ResourcePool,
    Separator,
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
from .handling import VerticalLift
from .operations import Operations
from .policies import KanbanLoop, ShiftSchedule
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
        shift_schedule: ShiftSchedule | None = None,
        conwip_limit: int | None = None,
        operations: Operations | None = None,
        production_plan=None,
    ) -> None:
        self.name = str(name)
        self.width = float(width)
        self.height = float(height)
        self.distance_method = distance_method.casefold()
        self.clearance = float(clearance)
        self.output_dir = Path(output_dir)
        self.shift_schedule = shift_schedule
        self.operations = operations or Operations()
        self.production_plan = production_plan
        self.conwip_limit = conwip_limit
        self.components: list[PhysicalComponent] = []
        self.products: list[Product] = []
        self.connections: list[Connection] = []
        self.pools: list[ResourcePool] = []
        self.kanban_loops: list[KanbanLoop] = []
        self.aisles: list[tuple[tuple[float, float], tuple[float, float]]] = []
        self.last_result: Any = None
        if self.width <= 0 or self.height <= 0:
            raise PlantConfigurationError("Plant width and height must be greater than zero feet.")
        if self.clearance < 0:
            raise PlantConfigurationError("Plant clearance cannot be negative.")
        if self.distance_method not in {"manhattan", "euclidean", "astar"}:
            raise PlantConfigurationError(
                "distance_method must be 'manhattan', 'euclidean', or 'astar'."
            )
        if self.conwip_limit is not None and (
            not isinstance(self.conwip_limit, int) or self.conwip_limit < 1
        ):
            raise PlantConfigurationError("conwip_limit must be a positive integer or None.")

    def add(self, *objects: Any) -> Plant:
        """Add components, Products, ResourcePools, or KanbanLoops and return this Plant."""
        for obj in objects:
            if isinstance(obj, (list, tuple, set)):
                self.add(*obj)
            elif isinstance(obj, Product):
                if obj not in self.products:
                    self.products.append(obj)
            elif isinstance(obj, ResourcePool):
                if obj not in self.pools:
                    self.pools.append(obj)
                for res in obj.resources:
                    self.add(res)
            elif isinstance(obj, KanbanLoop):
                if obj not in self.kanban_loops:
                    self.kanban_loops.append(obj)
            elif isinstance(obj, PhysicalComponent):
                if obj not in self.components:
                    self.components.append(obj)
                    if isinstance(obj, Staffing):
                        for role in CREW_ROLES:
                            worker = getattr(obj, role)
                            if isinstance(worker, Worker):
                                self.add(worker)
                    self._invalidate_nav_graph()
            else:
                raise PlantConfigurationError(
                    f"Cannot add {type(obj).__name__}; add a plant component, Product, ResourcePool, or KanbanLoop."
                )
        return self

    def add_kanban(
        self,
        upstream: PhysicalComponent,
        downstream: PhysicalComponent,
        cards: int,
        *,
        name: str = "",
    ) -> KanbanLoop:
        """Register a pull-control Kanban card loop between ``upstream`` and ``downstream``."""
        loop = KanbanLoop(upstream=upstream, downstream=downstream, cards=cards, name=name)
        self.kanban_loops.append(loop)
        return loop

    def add_aisle(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
    ) -> Plant:
        """Add an explicit aisle segment between ``start`` and ``end`` (feet) for spatial routing."""
        self.aisles.append(((float(start[0]), float(start[1])), (float(end[0]), float(end[1]))))
        self._invalidate_nav_graph()
        return self

    def connect(
        self,
        origin: PhysicalComponent,
        destination: PhysicalComponent,
        *,
        worker: Worker | None = None,
        transporter: Forklift | AGV | None = None,
        pool: ResourcePool | None = None,
        direct: bool = False,
        name: str | None = None,
        replace: bool = True,
    ) -> Connection:
        """Assign how material moves from ``origin`` to ``destination``.

        When ``replace=True`` (the default), any existing connection with the
        same ``(origin, destination)`` pair is replaced so redesign scenarios
        do not silently keep stale transport assignments. Set ``direct=True``
        for zero-travel adjacent handoffs (e.g., into/out of a Conveyor).
        """
        connection = Connection(
            origin, destination, worker, transporter, name, pool=pool, direct=direct
        )
        if replace:
            self.connections = [
                existing
                for existing in self.connections
                if not (existing.origin is origin and existing.destination is destination)
            ]
        self.connections.append(connection)
        for item in (origin, destination, worker, transporter, pool):
            if isinstance(item, (PhysicalComponent, ResourcePool)):
                self.add(item)
        return connection

    def path(
        self,
        a: PhysicalComponent | tuple[float, float],
        b: PhysicalComponent | tuple[float, float],
    ) -> tuple[list[tuple[float, float]], float]:
        """Return ``(waypoints, distance)`` between ``a`` and ``b`` using the configured model."""
        p1 = a.center if isinstance(a, PhysicalComponent) else (float(a[0]), float(a[1]))
        p2 = b.center if isinstance(b, PhysicalComponent) else (float(b[0]), float(b[1]))
        if self.distance_method == "astar":
            nav = getattr(self, "_nav_graph", None)
            if nav is None:
                from .spatial import NavGraph

                nav = NavGraph(self)
                self._nav_graph = nav
            return nav.shortest_path(p1, p2)
        dx, dy = abs(p2[0] - p1[0]), abs(p2[1] - p1[1])
        if self.distance_method == "manhattan":
            if dx > 0 and dy > 0:
                return [p1, (p2[0], p1[1]), p2], dx + dy
            return [p1, p2], dx + dy
        return [p1, p2], math.hypot(dx, dy)

    def distance(
        self,
        a: PhysicalComponent | tuple[float, float],
        b: PhysicalComponent | tuple[float, float],
    ) -> float:
        """Calculate center-to-center distance using the configured model."""
        _, dist = self.path(a, b)
        return dist

    def _invalidate_nav_graph(self) -> None:
        self._nav_graph = None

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
        self._invalidate_nav_graph()
        return target

    def copy(self) -> Plant:
        """Return an independent scenario copy without transient run state."""
        memo: dict[int, Any] = {}
        if self.last_result is not None:
            memo[id(self.last_result)] = None
        if getattr(self, "_nav_graph", None) is not None:
            memo[id(self._nav_graph)] = None
        clone = copy.deepcopy(self, memo or None)
        clone.last_result = None
        clone._nav_graph = None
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
        """Traverse all reachable physical edges across sequential steps and RouteDecisions."""
        route = product.route
        edges: list[tuple[PhysicalComponent, PhysicalComponent]] = []
        visited: set[tuple[int, PhysicalComponent | None]] = set()

        for item in route:
            if not isinstance(item, (PhysicalComponent, RouteDecision)):
                raise RoutingError(
                    f"Product {product.name} route contains unsupported {type(item).__name__}."
                )
        if not route or not isinstance(route[0], PhysicalComponent):
            raise RoutingError(
                f"Product {product.name} starts with a routing decision, not a Source."
            )

        stack: list[tuple[int, PhysicalComponent | None]] = [(0, None)]
        while stack:
            idx, override = stack.pop()
            state = (idx, override)
            if state in visited:
                continue
            visited.add(state)

            current = route[idx]
            if not isinstance(current, PhysicalComponent):
                continue
            if isinstance(current, Sink):
                continue

            if override is not None:
                edges.append((current, override))
                candidates = [i for i, c in enumerate(route) if c is override]
                if candidates:
                    stack.append((candidates[-1], None))
                continue

            next_idx = idx + 1
            if next_idx >= len(route):
                continue

            next_item = route[next_idx]
            if isinstance(next_item, PhysicalComponent):
                edges.append((current, next_item))
                stack.append((next_idx, None))
            elif isinstance(next_item, RouteDecision):
                continuations = getattr(next_item, "continuations", None) or {}
                for dest in next_item.destinations():
                    edges.append((current, dest))
                    candidates = [i for i, c in enumerate(route) if c is dest]
                    if not candidates:
                        continue
                    forward = [i for i in candidates if i > next_idx]
                    if dest is current:
                        dest_idx = idx
                    elif forward:
                        dest_idx = forward[0]
                    else:
                        dest_idx = candidates[-1]
                    next_override = continuations.get(dest)
                    stack.append((dest_idx, next_override))

        return list(dict.fromkeys(edges))

    def connection(self, origin: PhysicalComponent, destination: PhysicalComponent) -> Connection | None:
        """Return the configured directed transport connection, if one exists."""
        return next(
            (c for c in self.connections if c.origin is origin and c.destination is destination),
            None,
        )

    def _check_staffing(self, equipment, fallback, registered, dependencies):
        mode = equipment.operating_mode
        name = equipment.name
        if mode not in equipment.allowed_modes:
            raise PlantConfigurationError(f"{name} supports operating modes {equipment.allowed_modes}.")
        if mode != "manual" and (equipment.operator is not None or equipment.operator_skill is not None):
            raise ResourceAssignmentError(f"{name} needs manual mode for a full-time operator.")
        if mode == "manual" and fallback and equipment.operator and fallback is not equipment.operator:
            raise ResourceAssignmentError(f"{name} has conflicting operator assignments.")
        operator = equipment._driver_for(fallback)
        if mode == "manual":
            if not isinstance(operator, Worker) or operator not in registered:
                raise ResourceAssignmentError(f"{name} requires an assigned Worker as operator.")
            skill = equipment.operator_skill or equipment.default_skill
            # Existing staffed vehicles accepted the general transport qualification.
            legacy = isinstance(equipment, Forklift) and equipment.operator_skill is None
            if not operator.has_skill(skill) and not (legacy and operator.has_skill("transport")):
                alternative = " or transport" if legacy else ""
                raise SkillError(f"{operator.name} needs {skill}{alternative} for {name}.")
        helpers = (equipment.loading_worker, equipment.unloading_worker)
        if mode == "semi_automatic" and not any(helpers):
            raise ResourceAssignmentError(f"{name} needs a loading_worker or unloading_worker.")
        if mode == "automatic" and any(helpers):
            raise ResourceAssignmentError(f"Use semi_automatic mode to assign handlers on {name}.")
        for helper, seconds in zip(helpers, (equipment.load_time, equipment.unload_time)):
            if not 0 <= seconds < math.inf:
                raise PlantConfigurationError(f"Invalid handling duration for {name}.")
            if helper is None:
                continue
            if not isinstance(helper, Worker) or helper not in registered or helper is operator:
                raise ResourceAssignmentError(f"{name} requires a separate registered handling worker.")
            if operator:
                dependencies.add(operator, helper)
            if not helper.has_skill(equipment.handling_skill):
                raise SkillError(f"{helper.name} needs {equipment.handling_skill} for {name}.")
            if not seconds:
                raise PlantConfigurationError(f"Specify positive handling time for {helper.name} on {name}.")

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
        for product in self.products:
            for key in product.attributes:
                if key in ("stock_lot", "stock_location") or str(key).startswith("_"):
                    raise PlantConfigurationError(f"{key} is reserved for simulation state.")
        product_names = [product.name for product in self.products]
        if len(product_names) != len(set(product_names)):
            raise PlantConfigurationError("Product names must be unique within a Plant.")
        self.operations.validate(self)
        if self.production_plan is not None or any(getattr(s, "arrival_plan", None) for s in self.components):
            from .planning import ProductionPlan
            (self.production_plan or ProductionPlan()).validate(self)
        component_set = set(self.components)
        dependencies = TopologicalSorter()
        for belt in self.components:
            if isinstance(belt, VerticalLift):
                self._check_staffing(belt, None, component_set, dependencies)
                if belt.failure_profile and belt.failure_profile.repair_worker in (
                    belt.operator, belt.loading_worker, belt.unloading_worker
                ) and belt.failure_profile.repair_worker is not None:
                    raise ResourceAssignmentError(f"{belt.name} needs a separate repair worker.")
            if isinstance(belt, Conveyor) and belt.failure_profile:
                profile = belt.failure_profile
                worker = profile.repair_worker
                if worker is not None and (not isinstance(worker, Worker) or worker not in component_set
                                           or not worker.has_skill(profile.required_skill)):
                    raise ResourceAssignmentError(f"{belt.name} needs one registered qualified repair worker.")
        required_edges: set[tuple[PhysicalComponent, PhysicalComponent]] = set()
        for product in self.products:
            physical = [item for item in product.route if isinstance(item, PhysicalComponent)]
            if not physical or not isinstance(physical[0], (Source, Combiner, Separator)):
                raise RoutingError(
                    f"Product {product.name} route must begin at a Source, Combiner, or Separator."
                )
            if not any(isinstance(item, (Sink, Combiner)) for item in physical) and not (
                    isinstance(physical[-1], Separator) and isinstance(physical[-1].outputs, list)):

                raise RoutingError(
                    f"Product {product.name} route must lead to a Sink or Combiner."
                )
            missing = [item.name for item in physical if item not in component_set]
            if missing:
                raise RoutingError(
                    f"Product {product.name} uses components not added to Plant: {', '.join(missing)}."
                )
            for machine in (item for item in physical if isinstance(item, Machine)):
                if isinstance(machine, Separator) and machine is physical[0]:
                    continue
                if isinstance(machine, Combiner):
                    out_name = (
                        machine.output_product.name
                        if isinstance(machine.output_product, Product)
                        else str(machine.output_product)
                    )
                    if product.name != out_name:
                        continue
                if machine.processing_times and product.name not in machine.processing_times:
                    raise PlantConfigurationError(
                        f"Machine {machine.name} has no processing time for Product {product.name!r}. "
                        "Add it to processing_times or remove the Machine from that Product route."
                    )
            required_edges.update(self._possible_edges(product))
        configured_products = set(product_names)
        for station in (c for c in self.components if isinstance(c, Separator)):
            if isinstance(station.outputs, list):
                valid = {p.name for p in self.products if p.route[0] is station}
                if any(getattr(out, "name", out) not in valid for out in station.outputs):
                    raise RoutingError(f"Each output route must start at {station.name}.")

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
        if self.production_plan:
            required_edges.update(self.production_plan.transfer_edges)
        for origin, destination in required_edges:
            if origin is destination:
                continue
            connection = self.connection(origin, destination)
            if connection is None:
                raise RoutingError(
                    f"RoutingError: Product flow requires {origin.name} -> {destination.name}, "
                    "but no connection exists. Use plant.connect(...) with a Worker or AGV."
                )
            vehicles = connection.pool.resources if connection.pool else [connection.transporter]
            equipment = [v for v in vehicles if isinstance(v, Staffing)]
            if connection.transporter and connection.pool:
                raise ResourceAssignmentError(f"{connection.name} must use one carrier or pool.")
            if equipment and connection.direct:
                raise ResourceAssignmentError(f"{connection.name} cannot combine equipment with direct=True.")
            for vehicle in equipment:
                self._check_staffing(vehicle, connection.worker, component_set, dependencies)
            if connection.direct:
                continue
            if (
                connection.transporter is None
                and connection.worker is None
                and connection.pool is None
            ):
                raise ResourceAssignmentError(
                    f"Connection {connection.name} requires movement but has no Worker, "
                    "autonomous transporter, ResourcePool, or direct=True."
                )
            for vehicle in vehicles:
                if isinstance(vehicle, (AGV, Forklift)):
                    vehicle.validate_stop(connection.origin.center)
                    vehicle.validate_stop(connection.destination.center)
                    if vehicle.home_position:
                        vehicle.validate_stop(vehicle.home_position)
            if equipment and not any(v.operating_mode == "manual" for v in equipment) and connection.worker is not None:
                warnings.warn(
                    f"{connection.name} is autonomous; assigned Worker "
                    f"{connection.worker.name} will not be used.", stacklevel=2
                )
            if not equipment and connection.worker and not connection.worker.has_skill("transport"):
                raise SkillError(
                    f"SkillError: Worker {connection.worker.name} is assigned to {connection.name} "
                    "but lacks the 'transport' skill. Add it or assign another Worker."
                )
        for machine in (item for item in self.components if isinstance(item, Machine)):
            def crew(assignment, skill, role):
                if assignment is None:
                    return []
                pool = isinstance(assignment, ResourcePool)
                people = assignment.resources if pool else (
                    [assignment] if isinstance(assignment, Worker) else list(assignment))
                if not people or any(not isinstance(w, Worker) or w not in component_set for w in people):
                    raise ResourceAssignmentError(f"{machine.name} has invalid Workers for {role} or a Worker not added to the Plant.")
                if len(set(people)) != len(people):
                    raise ResourceAssignmentError(f"Duplicate {role} on {machine.name}.")
                eligible = [w for w in people if w.has_skill(skill)]
                if not eligible or (not pool and len(eligible) < len(people)):
                    raise SkillError(f"{machine.name} needs {role} with skill {skill!r}.")
                return eligible

            from .equipment import validate_equipment
            validate_equipment(machine, self, crew)
            operators = crew(machine.worker, machine.required_skill, "operators")
            crew(machine.setup_worker, None, "setup")
            profile = machine.failure_profile
            if profile:
                technicians = crew(profile.repair_worker, profile.required_skill, "repair")
                for operator in operators:
                    for tech in technicians:
                        dependencies.add(operator, tech)
            incoming = any(destination is machine for _, destination in required_edges)
            if not incoming:
                warnings.warn(
                    f"{machine.name} has no incoming Product route and will never receive material.",
                    stacklevel=2,
                )
        try:
            dependencies.prepare()
        except CycleError as exc:
            names = " → ".join(worker.name for worker in exc.args[1])
            raise ResourceAssignmentError(f"Operators could wait on one another during handling or repair: {names}.") from exc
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
        warm_up: float = 0.0,
        record_traces: bool = True,
    ) -> Any:
        """Run one experiment and drain all WIP after the arrival cutoff."""
        self.validate()
        if duration <= 0:
            raise PlantConfigurationError("Simulation duration must be greater than zero seconds.")
        if warm_up < 0 or warm_up >= duration:
            raise PlantConfigurationError(
                "warm_up must be nonnegative and strictly less than duration."
            )
        from .engine import SimulationEngine

        self.last_result = SimulationEngine(
            self,
            float(duration),
            seed,
            event_log,
            warm_up=float(warm_up),
            record_traces=record_traces,
        ).run()
        return self.last_result

    def run_replications(
        self,
        replications: int = 3,
        *,
        duration: float = 28_800,
        seed: int | None = None,
        event_log: bool = False,
        warm_up: float = 0.0,
        record_traces: bool = True,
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
                warm_up=warm_up,
                record_traces=record_traces,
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
