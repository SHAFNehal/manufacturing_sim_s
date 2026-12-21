"""Student-facing manufacturing components and simulation entities."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count
from math import inf
from typing import Any, Iterable, Mapping, Sequence

from .distributions import Constant, Distribution, as_distribution
from .equipment import MachineCycle, Settings
from .exceptions import PlantConfigurationError
from .extensions import ProcessingTimeRule
from .policies import VALID_QUEUE_DISCIPLINES, FailureProfile, ShiftSchedule


def _position(value: Sequence[float]) -> tuple[float, float]:
    if len(value) != 2:
        raise PlantConfigurationError("A position must contain exactly (x, y) coordinates.")
    return float(value[0]), float(value[1])


@dataclass(eq=False)
class PhysicalComponent:
    """Base for a named object positioned in a plant.

    ``position`` is the bottom-left corner and all dimensions are feet.
    """

    name: str
    position: tuple[float, float]
    width: float
    depth: float
    is_stationary: bool = field(default=True, init=False, repr=False)

    def __post_init__(self) -> None:
        self.position = _position(self.position)
        self.width = float(self.width)
        self.depth = float(self.depth)
        if not self.name.strip():
            raise PlantConfigurationError("Every component needs a nonempty name.")

    @property
    def center(self) -> tuple[float, float]:
        """Return the center point of the component footprint in feet."""
        return self.position[0] + self.width / 2, self.position[1] + self.depth / 2


@dataclass(eq=False)
class MobileResource(PhysicalComponent):
    """Base for Workers and transport equipment that move during a run."""

    speed: float = 4.0
    home_position: tuple[float, float] | None = None
    return_to_home_after: float | None = None
    is_stationary: bool = field(default=False, init=False, repr=False)

    def __post_init__(self) -> None:
        super().__post_init__()
        self.speed = float(self.speed)
        if self.speed <= 0:
            raise PlantConfigurationError(f"{self.name} speed must be greater than zero ft/s.")
        if self.home_position is not None:
            self.home_position = _position(self.home_position)
        if self.return_to_home_after is not None and self.return_to_home_after < 0:
            raise PlantConfigurationError(
                f"{self.name} return_to_home_after must be nonnegative."
            )


@dataclass(eq=False)
class Worker(MobileResource):
    """An individual who can move material and/or operate Machines.

    Example: ``Worker('Alex', (5, 5), skills=['transport', 'cutting'])``.
    """

    width: float = 1.5
    depth: float = 1.5
    speed: float = 4.0
    skills: list[str] | str = "all"
    shift_schedule: ShiftSchedule | None = None

    def has_skill(self, skill: str | None) -> bool:
        """Return whether this Worker has ``skill``; ``skills='all'`` is universal."""
        if skill is None or self.skills == "all":
            return True
        skills = [self.skills] if isinstance(self.skills, str) else self.skills
        return skill.casefold() in {item.casefold() for item in skills}


CREW_ROLES = ("operator", "loading_worker", "unloading_worker")
MODES = ("manual", "semi_automatic", "automatic")


@dataclass(eq=False, kw_only=True)
class Staffing:
    """Workers assigned to equipment by reference, shared with all other plant tasks."""
    operating_mode: str = "automatic"
    operator: Worker | None = None
    loading_worker: Worker | None = None
    unloading_worker: Worker | None = None
    operator_skill: str | None = None
    allowed_modes = MODES
    default_skill = "transport"
    handling_skill = "transport"

    def _driver_for(self, fallback=None):
        if self.operating_mode == "manual":
            return self.operator or fallback
        return None


@dataclass(eq=False)
class Carrier(MobileResource, Staffing):
    """Shared travel and per-part handling contract for powered and manual equipment."""

    capacity: int = 1
    dwell_time: float = 0.0
    load_time: float = field(default=0, kw_only=True)
    unload_time: float = field(default=0, kw_only=True)
    allowed_modes = ("automatic", "semi_automatic")
    battery_powered = False
    floor_traffic = True
    multi_stop = False

    def __post_init__(self):
        super().__post_init__()
        if type(self.capacity) is not int or self.capacity < 1:
            raise PlantConfigurationError(f"{self.name} capacity must be at least 1.")
        for key in ("speed", "dwell_time", "load_time", "unload_time"):
            value = float(getattr(self, key))
            if not 0 <= value < inf:
                raise PlantConfigurationError(f"{self.name} invalid {key}.")
            setattr(self, key, value)

    def validate_stop(self, point):
        """Check a pickup or drop-off center against this carrier's workspace."""

    def path(self, plant, start, end, blocked):
        """Return waypoints and feet. blocked(path) checks current traffic."""
        return plant.path(start, end)

    def travel_seconds(self, distance, loaded):
        """Override for application-specific motion."""
        return distance / self.speed


@dataclass(eq=False)
class Forklift(Carrier):
    """Driver-operated equipment."""
    operating_mode: str = field(default="manual", kw_only=True)
    allowed_modes = ("manual",)
    default_skill = "forklift_operator"
    width: float = 4
    depth: float = 8
    speed: float = 8


@dataclass(eq=False)
class AGV(Carrier):
    """Autonomous guided vehicle."""
    width: float = 3
    depth: float = 5
    speed: float = 6
    battery_powered = True


@dataclass(eq=False)
class ResourcePool:
    """A managed pool of mobile resources (Workers, AGVs, or Forklifts) with a dispatch rule.

    ``dispatch_rule`` may be ``"nearest_idle"``, ``"round_robin"``, ``"least_utilized"``,
    or a :class:`Policy` object implementing ``select_action(obs, valid_actions, context)``.
    """

    name: str
    resources: list[MobileResource]
    dispatch_rule: Any = "nearest_idle"

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise PlantConfigurationError("ResourcePool needs a nonempty name.")
        self.resources = list(self.resources)
        if not self.resources:
            raise PlantConfigurationError(f"ResourcePool {self.name} must contain at least one resource.")
        if isinstance(self.dispatch_rule, str):
            self.dispatch_rule = self.dispatch_rule.casefold()
            if self.dispatch_rule not in {"nearest_idle", "round_robin", "least_utilized"}:
                raise PlantConfigurationError(
                    "ResourcePool dispatch_rule must be 'nearest_idle', 'round_robin', "
                    "'least_utilized', or a Policy object."
                )


@dataclass(eq=False)
class Source(PhysicalComponent):
    """A physical input area that generates Parts.

    ``arrivals`` is the time between batches in seconds. Products can be assigned
    directly or inferred from Product routes that begin at this Source.
    """

    arrivals: Distribution | float = field(default_factory=lambda: Constant(60))
    batch_size: int = 1
    products: Any = None
    product_mix: Mapping[Any, float] | None = None
    arrival_plan: Any = None

    def __post_init__(self) -> None:
        super().__post_init__()
        self.arrivals = as_distribution(self.arrivals)
        if not isinstance(self.batch_size, int) or self.batch_size < 1:
            raise PlantConfigurationError(f"{self.name} batch_size must be at least 1.")
        if isinstance(self.arrivals, Constant) and self.arrivals.value <= 0:
            raise PlantConfigurationError(
                f"{self.name} interarrival time must be greater than zero seconds."
            )


@dataclass(eq=False)
class Machine(PhysicalComponent):
    """A processing resource with an automatically managed input queue."""

    processing_time: Distribution | float | None = None
    processing_times: Mapping[str, Distribution | float] | None = None
    worker: Worker | Sequence[Worker] | ResourcePool | None = None
    required_skill: str | None = None
    capacity: int = 1
    setup_times: Mapping[tuple[str, str], Distribution | float] | None = None
    setup_worker: Worker | None = None
    failure_profile: FailureProfile | None = None
    shift_schedule: ShiftSchedule | None = None
    queue_discipline: str = "FIFO"
    cycle: MachineCycle = field(default_factory=MachineCycle, kw_only=True)
    equipment: Settings | None = field(default=None, kw_only=True)
    processing_rule: ProcessingTimeRule | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.processing_time is None and not self.processing_times:
            raise PlantConfigurationError(
                f"{self.name} needs processing_time or product-specific processing_times."
            )
        if self.processing_time is not None:
            self.processing_time = as_distribution(self.processing_time)
        if self.processing_times:
            self.processing_times = {
                str(name): as_distribution(value) for name, value in self.processing_times.items()
            }
        if self.setup_times:
            self.setup_times = {
                (str(pair[0]), str(pair[1])): as_distribution(value)
                for pair, value in self.setup_times.items()
            }
        if not isinstance(self.capacity, int) or self.capacity < 1:
            raise PlantConfigurationError(f"{self.name} capacity must be at least 1.")
        if isinstance(self.queue_discipline, str):
            self.queue_discipline = self.queue_discipline.upper()
            if self.queue_discipline not in VALID_QUEUE_DISCIPLINES:
                raise PlantConfigurationError(
                    f"{self.name} queue_discipline must be one of {sorted(VALID_QUEUE_DISCIPLINES)}."
                )

    @property
    def workers(self) -> list[Worker]:
        """Return assigned operators as a list (empty when a ResourcePool is used)."""
        if self.worker is None or isinstance(self.worker, ResourcePool):
            return []
        if isinstance(self.worker, Worker):
            return [self.worker]
        return list(self.worker)

    def setup_time_for(self, prev_product: str | None, next_product: str) -> Distribution | None:
        """Return the changeover distribution when switching from ``prev_product`` to ``next_product``."""
        if not self.setup_times or prev_product is None or prev_product == next_product:
            return None
        return self.setup_times.get((prev_product, next_product))

    def time_for(self, product_name: str) -> Distribution:
        """Return the processing-time distribution for a Product name."""
        if self.processing_times:
            if product_name not in self.processing_times:
                raise PlantConfigurationError(
                    f"{self.name} has no processing time for Product {product_name!r}."
                )
            return self.processing_times[product_name]
        assert isinstance(self.processing_time, Distribution)
        return self.processing_time


@dataclass(eq=False)
class Conveyor(PhysicalComponent):
    """A powered conveyor belt with transit time, optional capacity, and accumulation behavior."""

    speed: float = 2.0
    length: float | None = None
    capacity: int | None = None
    accumulating: bool = True
    failure_profile: FailureProfile | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        self.speed = float(self.speed)
        if self.speed <= 0:
            raise PlantConfigurationError(f"{self.name} speed must be greater than zero ft/s.")
        if self.length is not None:
            self.length = float(self.length)
            if self.length <= 0:
                raise PlantConfigurationError(f"{self.name} length must be positive.")
        if self.capacity is not None and (
            not isinstance(self.capacity, int) or self.capacity < 1
        ):
            raise PlantConfigurationError(f"{self.name} capacity must be positive or None.")

    @property
    def effective_length(self) -> float:
        """Belt length in feet (defaults to ``max(width, depth)``)."""
        return self.length if self.length is not None else max(self.width, self.depth)

    @property
    def transit_time(self) -> float:
        """Unimpeded transit time across the belt in seconds."""
        return self.effective_length / self.speed


@dataclass(eq=False)
class Combiner(Machine):
    """An assembly/kitting station that combines required input Parts into one output Product."""

    recipe: Mapping[Any, int] = field(default_factory=dict)
    output_product: Any = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.recipe:
            raise PlantConfigurationError(f"Combiner {self.name} requires a non-empty recipe.")
        normalized: dict[str, int] = {}
        for key, qty in self.recipe.items():
            name = key.name if isinstance(key, Product) else str(key)
            if not isinstance(qty, int) or qty < 1:
                raise PlantConfigurationError(
                    f"Combiner {self.name} recipe quantity for {name!r} must be a positive integer."
                )
            normalized[name] = qty
        self.recipe = normalized
        if self.output_product is None:
            raise PlantConfigurationError(f"Combiner {self.name} requires an output_product.")


@dataclass(eq=False)
class Separator(Machine):
    """An unpacking/splitting station that splits one incoming Part into multiple outgoing Parts."""

    outputs: Sequence[Any] | int = 2

    def __post_init__(self) -> None:
        super().__post_init__()
        if isinstance(self.outputs, int):
            if self.outputs < 2:
                raise PlantConfigurationError(
                    f"Separator {self.name} integer outputs must be at least 2."
                )
        else:
            self.outputs = list(self.outputs)
            if len(self.outputs) < 1:
                raise PlantConfigurationError(
                    f"Separator {self.name} outputs sequence must not be empty."
                )


@dataclass(eq=False)
class Buffer(PhysicalComponent):
    """Intentional intermediate storage; ``capacity=None`` means unlimited."""

    capacity: int | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.capacity is not None and (
            not isinstance(self.capacity, int) or self.capacity < 1
        ):
            raise PlantConfigurationError(f"{self.name} capacity must be positive or None.")


@dataclass(eq=False)
class Sink(PhysicalComponent):
    """A finished-goods location; a unit is produced only on arrival here."""


@dataclass(eq=False)
class Product:
    """A product definition containing its process route and Part attributes.

    ``attributes`` are copied to every generated Part. They provide a
    callback-free way to drive :class:`ConditionalRoute` decisions.

    Example: ``Product("Priority", [source, decision, sink], {"grade": "A"})``.
    """

    name: str
    route: list[Any]
    attributes: Mapping[str, Any] = field(default_factory=dict)
    priority: int = 0
    due_time_offset: float | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise PlantConfigurationError("Every Product needs a nonempty name.")
        from .routing import Route

        route_edges = [item for item in self.route if isinstance(item, Route)]
        if route_edges:
            if len(route_edges) != len(self.route):
                raise PlantConfigurationError(
                    f"Product {self.name} cannot mix Route edges with component/decision items. "
                    "Use either [Route(...), ...] or [source, machine, sink]."
                )
            normalized: list[Any] = []
            for edge in route_edges:
                if not normalized:
                    normalized.append(edge.origin)
                elif normalized[-1] is not edge.origin:
                    raise PlantConfigurationError(
                        f"Product {self.name} Route edges are disconnected at {edge.origin.name}."
                    )
                normalized.append(edge.destination)
            self.route = normalized
        if len(self.route) < 2:
            raise PlantConfigurationError(f"Product {self.name} route needs at least Source and Sink.")
        self.attributes = dict(self.attributes)


_part_counter = count(1)


@dataclass(eq=False)
class Part:
    """One simulation entity with a complete event history."""

    product: Product
    created_time: float
    current_location: PhysicalComponent
    part_id: str = field(default_factory=lambda: f"Part-{next(_part_counter):06d}")
    travel_distance: float = 0.0
    waiting_time: float = 0.0
    processing_time: float = 0.0
    transport_time: float = 0.0
    completion_time: float | None = None
    scrapped_time: float | None = None
    scrap_reason: str | None = None
    history: list[dict[str, Any]] = field(default_factory=list)
    attributes: dict[str, Any] = field(default_factory=dict)
    route_index: int = 0
    waiting_by_category: dict[str, float] = field(default_factory=dict)
    rework_counts: dict[str, int] = field(default_factory=dict)
    priority: int = 0
    due_time: float | None = None

    @property
    def product_type(self) -> str:
        """Return the Product name for convenient inspection."""
        return self.product.name

    @property
    def lead_time(self) -> float | None:
        """Return creation-to-Sink time for a completed Part."""
        if self.completion_time is None:
            return None
        return self.completion_time - self.created_time

    @property
    def scrap_system_time(self) -> float | None:
        """Return creation-to-scrap time, or ``None`` for a nonscrapped Part.

        Example: ``part.scrap_system_time`` returns seconds spent in the system
        before a terminal quality decision.
        """
        if self.scrapped_time is None:
            return None
        return self.scrapped_time - self.created_time

    def record(self, timestamp: float, event_type: str, **details: Any) -> None:
        """Append an event to this Part's inspectable history."""
        self.history.append({"timestamp": float(timestamp), "event_type": event_type, **details})


def reset_part_ids() -> None:
    """Reset deterministic Part numbering at the beginning of a run."""
    global _part_counter
    _part_counter = count(1)
