"""Student-facing manufacturing components and simulation entities."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count
from math import inf
from typing import Any, Iterable, Mapping, Sequence

from .distributions import Constant, Distribution, as_distribution
from .exceptions import PlantConfigurationError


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
    is_stationary: bool = field(default=False, init=False, repr=False)

    def __post_init__(self) -> None:
        super().__post_init__()
        self.speed = float(self.speed)
        if self.speed <= 0:
            raise PlantConfigurationError(f"{self.name} speed must be greater than zero ft/s.")


@dataclass(eq=False)
class Worker(MobileResource):
    """An individual who can move material and/or operate Machines.

    Example: ``Worker('Alex', (5, 5), skills=['transport', 'cutting'])``.
    """

    width: float = 1.5
    depth: float = 1.5
    speed: float = 4.0
    skills: list[str] | str = "all"

    def has_skill(self, skill: str | None) -> bool:
        """Return whether this Worker has ``skill``; ``skills='all'`` is universal."""
        if skill is None or self.skills == "all":
            return True
        return skill.casefold() in {item.casefold() for item in self.skills}


@dataclass(eq=False)
class Forklift(MobileResource):
    """Worker-operated transport equipment with one-unit carrying capacity."""

    width: float = 4.0
    depth: float = 8.0
    speed: float = 8.0
    capacity: int = 1

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.capacity, int) or self.capacity < 1:
            raise PlantConfigurationError(f"{self.name} capacity must be at least 1.")


@dataclass(eq=False)
class AGV(MobileResource):
    """An autonomous guided vehicle; no Worker is required."""

    width: float = 3.0
    depth: float = 5.0
    speed: float = 6.0
    capacity: int = 1

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.capacity, int) or self.capacity < 1:
            raise PlantConfigurationError(f"{self.name} capacity must be at least 1.")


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
    worker: Worker | Sequence[Worker] | None = None
    required_skill: str | None = None
    capacity: int = 1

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
        if not isinstance(self.capacity, int) or self.capacity < 1:
            raise PlantConfigurationError(f"{self.name} capacity must be at least 1.")

    @property
    def workers(self) -> list[Worker]:
        """Return assigned operators as a list."""
        if self.worker is None:
            return []
        if isinstance(self.worker, Worker):
            return [self.worker]
        return list(self.worker)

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
