"""Connections and structured, callback-free routing decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from .components import AGV, Forklift, Part, PhysicalComponent, Worker
from .exceptions import RoutingError


@dataclass(eq=False)
class Connection:
    """The assigned movement resources between two physical locations."""

    origin: PhysicalComponent
    destination: PhysicalComponent
    worker: Worker | None = None
    transporter: Forklift | AGV | None = None
    name: str | None = None
    pool: Any = None
    direct: bool = False

    def __post_init__(self) -> None:
        if self.name is None:
            self.name = f"{self.origin.name} -> {self.destination.name}"


@dataclass(frozen=True)
class Route:
    """One connected edge in an alternative Product route declaration.

    Example: ``Product("A", [Route(source, machine), Route(machine, sink)])``.
    """

    origin: PhysicalComponent
    destination: PhysicalComponent
    label: str | None = None


class RouteDecision:
    """Base class for a structured routing decision in ``Product.route``."""

    def choose(self, part: Part, rng: np.random.Generator) -> PhysicalComponent | None:
        """Choose the next component, or ``None`` to scrap the Part."""
        raise NotImplementedError

    def destinations(self) -> list[PhysicalComponent]:
        """Return all physical destinations possible during validation."""
        raise NotImplementedError


@dataclass(eq=False)
class ConditionalRoute(RouteDecision):
    """Choose a destination from a Part or Product attribute without callbacks.

    Example: ``ConditionalRoute("grade", {"A": premium}, default=standard)``
    reads ``Product(attributes={"grade": "A"})`` for each generated Part.
    """

    attribute: str
    cases: Mapping[Any, PhysicalComponent]
    default: PhysicalComponent
    continuations: Mapping[PhysicalComponent, PhysicalComponent] | None = None

    def choose(self, part: Part, rng: np.random.Generator) -> PhysicalComponent:
        value = part.attributes.get(self.attribute, getattr(part, self.attribute, None))
        destination = self.cases.get(value, self.default)
        if self.continuations and destination in self.continuations:
            part.attributes["_route_override"] = self.continuations[destination]
        return destination

    def destinations(self) -> list[PhysicalComponent]:
        return list(dict.fromkeys([*self.cases.values(), self.default]))


@dataclass(eq=False)
class ProbabilisticRoute(RouteDecision):
    """Choose among destinations using explicit probabilities that sum to one."""

    probabilities: Mapping[PhysicalComponent, float]
    continuations: Mapping[PhysicalComponent, PhysicalComponent] | None = None

    def __post_init__(self) -> None:
        if not self.probabilities:
            raise RoutingError("ProbabilisticRoute needs at least one destination.")
        values = [float(v) for v in self.probabilities.values()]
        if any(v < 0 for v in values) or not np.isclose(sum(values), 1.0):
            raise RoutingError("ProbabilisticRoute probabilities must be nonnegative and sum to 1.")

    def choose(self, part: Part, rng: np.random.Generator) -> PhysicalComponent:
        choices = list(self.probabilities)
        probabilities = list(self.probabilities.values())
        destination = choices[int(rng.choice(len(choices), p=probabilities))]
        if self.continuations and destination in self.continuations:
            part.attributes["_route_override"] = self.continuations[destination]
        return destination

    def destinations(self) -> list[PhysicalComponent]:
        return list(self.probabilities)


@dataclass(eq=False)
class ReworkRoute(RouteDecision):
    """Probabilistically revisit ``target`` up to ``max_reworks`` times."""

    target: PhysicalComponent
    probability: float
    next_component: PhysicalComponent
    max_reworks: int = 1
    key: str | None = None

    def __post_init__(self) -> None:
        if not 0 <= self.probability <= 1:
            raise RoutingError("ReworkRoute probability must be between 0 and 1.")
        if self.max_reworks < 0:
            raise RoutingError("ReworkRoute max_reworks cannot be negative.")

    def choose(self, part: Part, rng: np.random.Generator) -> PhysicalComponent:
        key = self.key or self.target.name
        count = part.rework_counts.get(key, 0)
        if count < self.max_reworks and rng.random() < self.probability:
            part.rework_counts[key] = count + 1
            return self.target
        return self.next_component

    def destinations(self) -> list[PhysicalComponent]:
        return [self.target, self.next_component]


@dataclass(eq=False)
class ScrapRoute(RouteDecision):
    """Scrap with a probability, otherwise continue to ``next_component``."""

    probability: float
    next_component: PhysicalComponent
    reason: str = "quality rejection"

    def __post_init__(self) -> None:
        if not 0 <= self.probability <= 1:
            raise RoutingError("ScrapRoute probability must be between 0 and 1.")

    def choose(self, part: Part, rng: np.random.Generator) -> PhysicalComponent | None:
        if rng.random() < self.probability:
            part.scrap_reason = self.reason
            return None
        return self.next_component

    def destinations(self) -> list[PhysicalComponent]:
        return [self.next_component]


@dataclass(eq=False)
class DynamicRoute(RouteDecision):
    """Policy-driven or RL-controlled routing decision across candidate destinations.

    If ``policy`` is provided, calls ``policy.select_action(obs, candidates, context)``.
    If ``policy`` is ``None`` and run inside :class:`PlantEnv` (``mode="event"``),
    pauses the engine at the decision epoch so an external RL agent chooses the branch.
    """

    candidates: Sequence[PhysicalComponent]
    policy: Any = None
    continuations: Mapping[PhysicalComponent, PhysicalComponent] | None = None
    name: str = "DynamicRoute"

    def __post_init__(self) -> None:
        self.candidates = list(self.candidates)
        if not self.candidates:
            raise RoutingError("DynamicRoute requires at least one candidate destination.")

    def choose(self, part: Part, rng: np.random.Generator) -> PhysicalComponent:
        destination = self.candidates[0]
        if self.policy is not None and callable(getattr(self.policy, "select_action", None)):
            chosen = self.policy.select_action(None, self.candidates, {"part": part, "route": self.name})
            if chosen in self.candidates:
                destination = chosen
        if self.continuations and destination in self.continuations:
            part.attributes["_route_override"] = self.continuations[destination]
        return destination

    def destinations(self) -> list[PhysicalComponent]:
        return list(self.candidates)
