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

    def update(self, now: float, value: float, *, record_timeline: bool = True) -> None:
        now_f = float(now)
        elapsed = now_f - self.last_time
        if elapsed > 0:
            self.area += self.value * elapsed
            if self.capacity is not None and self.value >= self.capacity:
                self.full_area += elapsed
        self.value = float(value)
        self.last_time = now_f
        self.maximum = max(self.maximum, self.value)
        if record_timeline:
            self.timeline.append((now_f, self.value))

    def reset_for_warmup(self, now: float) -> None:
        """Reset accumulated area/max at the warm-up boundary while preserving live value."""
        now_f = float(now)
        self.last_time = now_f
        self.area = 0.0
        self.full_area = 0.0
        self.maximum = self.value
        self.timeline = [(now_f, self.value)]

    def finalize(self, now: float, *, record_timeline: bool = True) -> None:
        self.update(float(now), self.value, record_timeline=record_timeline)

    def average(self, elapsed: float) -> float:
        return self.area / elapsed if elapsed > 0 else 0.0


def integrate_state_timeline(
    timeline: list[tuple[float, str]],
    start_time: float,
    end_time: float,
) -> dict[str, float]:
    """Integrate time spent in each state over [start_time, end_time]."""
    totals: dict[str, float] = {}
    if not timeline or end_time <= start_time:
        return totals
    ordered = sorted(timeline, key=lambda item: item[0])
    current_state = ordered[0][1]
    cursor = start_time
    for timestamp, state in ordered:
        if timestamp <= start_time:
            current_state = state
            continue
        if timestamp >= end_time:
            break
        if timestamp > cursor:
            totals[current_state] = totals.get(current_state, 0.0) + (timestamp - cursor)
            cursor = timestamp
        current_state = state
    if end_time > cursor:
        totals[current_state] = totals.get(current_state, 0.0) + (end_time - cursor)
    return totals


@dataclass
class MachineMetrics:
    cycles: int = 0
    processed: int = 0
    rejects: int = 0
    escaped: int = 0
    services: int = 0
    processing_time: float = 0.0
    setup_time: float = 0.0
    down_time: float = 0.0
    off_shift_time: float = 0.0
    blocked_time: float = 0.0
    waiting_for_worker_time: float = 0.0
    queue: TimeWeightedValue = field(default_factory=TimeWeightedValue)
    queue_waits: list[float] = field(default_factory=list)
    state_timeline: list[tuple[float, str]] = field(default_factory=lambda: [(0.0, "STARVED")])
    slot_timelines: list[list[tuple[float, str]]] = field(
        default_factory=lambda: [[(0.0, "STARVED")]]
    )

    @classmethod
    def for_capacity(cls, capacity: int) -> MachineMetrics:
        slots = [[(0.0, "STARVED")] for _ in range(max(1, capacity))]
        return cls(slot_timelines=slots)

    def set_slot_state(self, slot_index: int, now: float, state: str) -> None:
        now_f = float(now)
        slot_tl = self.slot_timelines[slot_index]
        if slot_tl[-1][1] != state:
            slot_tl.append((now_f, state))
        aggregate = self._aggregate_state()
        if self.state_timeline[-1][1] != aggregate:
            self.state_timeline.append((now_f, aggregate))

    def apply_calendar(self, schedule, end):
        """Overlay closures on idle and waiting intervals, including unstaffed slots."""
        changes = []
        for slot, timeline in enumerate(self.slot_timelines):
            for index, (start, state) in enumerate(timeline):
                finish = timeline[index + 1][0] if index + 1 < len(timeline) else end
                changes.append((start, slot, state))
                if state in ("PROCESSING", "SETUP"):
                    continue  # Non-preemptive work may finish in overtime.
                while start < finish:
                    if schedule.is_on_shift(start):
                        changes.append((start, slot, state))
                        boundary = schedule.next_off_shift(start)
                    else:
                        changes.append((start, slot, "OFF_SHIFT"))
                        boundary = schedule.next_on_shift(start)
                    if boundary <= start:
                        break
                    start = boundary
        first = self.slot_timelines[0][0][0]
        self.slot_timelines = [[(first, "STARVED")] for _ in self.slot_timelines]
        self.state_timeline = [(first, "STARVED")]
        for time, slot, state in sorted(changes, key=lambda row: row[0]):
            self.set_slot_state(slot, time, state)

    def _aggregate_state(self) -> str:
        states = {tl[-1][1] for tl in self.slot_timelines}
        for priority in (
            "DOWN",
            "OFF_SHIFT",
            "PROCESSING",
            "SETUP",
            "BLOCKED",
            "WAITING_FOR_WORKER",
            "STARVED",
            "IDLE",
        ):
            if priority in states:
                return priority
        return "STARVED"

    def reset_for_warmup(self, now: float) -> None:
        now_f = float(now)
        self.cycles = self.processed = self.rejects = self.escaped = self.services = 0
        self.processing_time = 0.0
        self.setup_time = 0.0
        self.down_time = 0.0
        self.off_shift_time = 0.0
        self.blocked_time = 0.0
        self.waiting_for_worker_time = 0.0
        self.queue.reset_for_warmup(now_f)
        self.queue_waits.clear()
        self.slot_timelines = [[(now_f, tl[-1][1])] for tl in self.slot_timelines]
        self.state_timeline = [(now_f, self._aggregate_state())]


@dataclass
class WorkerMetrics:
    empty_distance: float = 0.0
    loaded_distance: float = 0.0
    travel_time: float = 0.0
    operating_time: float = 0.0
    active_time: float = 0.0
    path: list[dict[str, Any]] = field(default_factory=list)

    def reset_for_warmup(self, now: float) -> None:
        self.empty_distance = 0.0
        self.loaded_distance = 0.0
        self.travel_time = 0.0
        self.operating_time = 0.0
        self.active_time = 0.0
        self.path = [seg for seg in self.path if seg["end"] > now]


@dataclass
class TransporterMetrics:
    trips: int = 0
    handling_time: float = 0.0
    charge: float = 1.0
    charges: int = 0
    charging_time: float = 0.0
    charge_wait: float = 0.0
    traffic_wait: float = 0.0
    empty_distance: float = 0.0
    loaded_distance: float = 0.0
    travel_time: float = 0.0
    active_motion_time: float = 0.0
    reserved_time: float = 0.0
    path: list[dict[str, Any]] = field(default_factory=list)

    def reset_for_warmup(self, now: float) -> None:
        self.empty_distance = 0.0
        self.loaded_distance = 0.0
        self.travel_time = 0.0
        self.trips = 0
        self.handling_time = 0.0
        self.charges = 0
        self.charging_time = self.charge_wait = self.traffic_wait = 0.0
        self.active_motion_time = 0.0
        self.reserved_time = 0.0
        self.path = [seg for seg in self.path if seg["end"] > now]


@dataclass
class BufferMetrics:
    occupancy: TimeWeightedValue
    waits: list[float] = field(default_factory=list)

    def reset_for_warmup(self, now: float) -> None:
        self.occupancy.reset_for_warmup(now)
        self.waits.clear()


@dataclass
class SourceMetrics:
    units_released: int = 0
    batches_released: int = 0
    product_mix: dict[str, int] = field(default_factory=dict)

    def reset_for_warmup(self) -> None:
        self.units_released = 0
        self.batches_released = 0
        self.product_mix.clear()


@dataclass
class MetricsCollector:
    """Central mutable metrics state for one isolated simulation run."""

    station_events: list[dict[str, Any]] = field(default_factory=list)
    ordered_parts: list[Any] = field(default_factory=list)
    inventory: list[dict[str, Any]] = field(default_factory=list)
    stalls: list[str] = field(default_factory=list)
    wip: TimeWeightedValue = field(default_factory=TimeWeightedValue)
    machines: dict[str, MachineMetrics] = field(default_factory=dict)
    workers: dict[str, WorkerMetrics] = field(default_factory=dict)
    transporters: dict[str, TransporterMetrics] = field(default_factory=dict)
    buffers: dict[str, BufferMetrics] = field(default_factory=dict)
    sources: dict[str, SourceMetrics] = field(default_factory=dict)
    event_log: list[dict[str, Any]] = field(default_factory=list)
    decision_log: list[dict[str, Any]] = field(default_factory=list)
    flow: dict[tuple[str, str, str], dict[str, float]] = field(default_factory=dict)
    completed_timeline: list[tuple[float, int]] = field(default_factory=lambda: [(0.0, 0)])
    scrap_timeline: list[tuple[float, int]] = field(default_factory=lambda: [(0.0, 0)])
    event_log_enabled: bool = False
    record_traces: bool = True

    def log(self, timestamp: float, event_type: str, **fields: Any) -> None:
        if not self.event_log_enabled or not self.record_traces:
            return
        self.event_log.append({"timestamp": float(timestamp), "event_type": event_type, **fields})

    def log_decision(self, timestamp: float, decision_type: str, **fields: Any) -> None:
        if not self.record_traces:
            return
        self.decision_log.append(
            {"timestamp": float(timestamp), "decision_type": decision_type, **fields}
        )

    def reset_for_warmup(self, now: float) -> None:
        now_f = float(now)
        self.wip.reset_for_warmup(now_f)
        for m in self.machines.values():
            m.reset_for_warmup(now_f)
        for w in self.workers.values():
            w.reset_for_warmup(now_f)
        for t in self.transporters.values():
            t.reset_for_warmup(now_f)
        for b in self.buffers.values():
            b.reset_for_warmup(now_f)
        for s in self.sources.values():
            s.reset_for_warmup()
        self.flow.clear()
        self.completed_timeline = [(now_f, 0)]
        self.scrap_timeline = [(now_f, 0)]
        self.event_log.clear()
        self.decision_log.clear()
