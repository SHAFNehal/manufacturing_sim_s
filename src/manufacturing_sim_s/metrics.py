"""Internal time-weighted and resource metric collectors."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class TimeWeightedValue:
    """Integrate a changing value exactly over simulation time."""

    value: float = 0.0
    last_time: float = 0.0
    area: float = 0.0
    maximum: float = 0.0
    full_area: float = 0.0
    capacity: float | None = None
    timeline: list[tuple[float, float]] = field(default_factory=lambda: [(0.0, 0.0)])

    def update(self, now: float, value: float) -> None:
        elapsed = float(now) - self.last_time
        self.area += self.value * elapsed
        if self.capacity is not None and self.value >= self.capacity:
            self.full_area += elapsed
        self.value = float(value)
        self.last_time = float(now)
        self.maximum = max(self.maximum, self.value)
        self.timeline.append((float(now), self.value))

    def finalize(self, now: float) -> None:
        self.update(float(now), self.value)

    def average(self, elapsed: float) -> float:
        return self.area / elapsed if elapsed > 0 else 0.0


@dataclass
class MachineMetrics:
    processing_time: float = 0.0
    blocked_time: float = 0.0
    waiting_for_worker_time: float = 0.0
    queue: TimeWeightedValue = field(default_factory=TimeWeightedValue)
    queue_waits: list[float] = field(default_factory=list)
    state_timeline: list[tuple[float, str]] = field(default_factory=lambda: [(0.0, "STARVED")])


@dataclass
class WorkerMetrics:
    empty_distance: float = 0.0
    loaded_distance: float = 0.0
    travel_time: float = 0.0
    operating_time: float = 0.0
    active_time: float = 0.0
    path: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class TransporterMetrics:
    empty_distance: float = 0.0
    loaded_distance: float = 0.0
    travel_time: float = 0.0
    active_motion_time: float = 0.0
    reserved_time: float = 0.0
    path: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class BufferMetrics:
    occupancy: TimeWeightedValue
    waits: list[float] = field(default_factory=list)


@dataclass
class SourceMetrics:
    units_released: int = 0
    batches_released: int = 0
    product_mix: dict[str, int] = field(default_factory=dict)


@dataclass
class MetricsCollector:
    """Central mutable metrics state for one isolated simulation run."""

    wip: TimeWeightedValue = field(default_factory=TimeWeightedValue)
    machines: dict[str, MachineMetrics] = field(default_factory=dict)
    workers: dict[str, WorkerMetrics] = field(default_factory=dict)
    transporters: dict[str, TransporterMetrics] = field(default_factory=dict)
    buffers: dict[str, BufferMetrics] = field(default_factory=dict)
    sources: dict[str, SourceMetrics] = field(default_factory=dict)
    event_log: list[dict[str, Any]] = field(default_factory=list)
    flow: dict[tuple[str, str, str], dict[str, float]] = field(default_factory=dict)
    completed_timeline: list[tuple[float, int]] = field(default_factory=lambda: [(0.0, 0)])
    scrap_timeline: list[tuple[float, int]] = field(default_factory=lambda: [(0.0, 0)])
    event_log_enabled: bool = False

    def log(self, timestamp: float, event_type: str, **fields: Any) -> None:
        if not self.event_log_enabled:
            return
        self.event_log.append({"timestamp": float(timestamp), "event_type": event_type, **fields})
