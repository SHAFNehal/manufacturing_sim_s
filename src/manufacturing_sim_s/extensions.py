"""Version 1 processing-time hooks. JSON can only select built-in rules."""
from dataclasses import dataclass
from math import isfinite
from typing import Protocol

from .exceptions import PlantConfigurationError, SimulationError

EXTENSION_API_VERSION = 1


@dataclass(frozen=True)
class Cycle:
    """Per-slot context before collaborative labor divides processing time."""
    machine: str
    product: str
    slot: int
    completed_cycles: int
    base_time: float
    now: float


class ProcessingTimeRule(Protocol):
    def processing_time(self, cycle: Cycle) -> float:
        """Return a nonnegative duration in seconds."""
        ...


@dataclass(frozen=True)
class ToolWear:
    """Increase sampled processing time linearly per completed slot cycle."""
    rate: float

    def __post_init__(self):
        if type(self.rate) not in (int, float) or not isfinite(self.rate) or self.rate < 0:
            raise PlantConfigurationError("Tool wear rate must be finite and nonnegative.")

    def processing_time(self, cycle: Cycle) -> float:
        return cycle.base_time * (1 + self.rate * cycle.completed_cycles)


def apply_rule(rule: ProcessingTimeRule, cycle: Cycle) -> float:
    try:
        value = rule.processing_time(cycle)
        if type(value) not in (float, int) or not isfinite(value) or value < 0:
            raise ValueError("expected finite, nonnegative seconds")
        return float(value)
    except Exception as exc:
        raise SimulationError(
            f"Processing rule failed on {cycle.machine} slot {cycle.slot}: {exc}"
        ) from exc
