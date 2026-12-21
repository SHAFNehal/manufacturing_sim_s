"""Industrial DES policies: breakdowns, shift calendars, Kanban loops, and ML/RL policy protocol."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, Sequence, runtime_checkable

from math import isfinite

from .distributions import Constant, Distribution, as_distribution
from .exceptions import PlantConfigurationError

VALID_QUEUE_DISCIPLINES = frozenset({"FIFO", "LIFO", "SPT", "EDD", "PRIORITY"})


@runtime_checkable
class Policy(Protocol):
    """Uniform decision-policy protocol shared by heuristics and ML/RL agents."""

    def select_action(
        self,
        observation: Any,
        valid_actions: Sequence[Any],
        context: dict[str, Any] | None = None,
    ) -> Any:
        """Choose an action from ``valid_actions`` given ``observation`` and ``context``."""
        ...


@dataclass(eq=False)
class FailureProfile:
    """Machine or Conveyor breakdown and maintenance profile.

    Parameters
    ----------
    mtbf:
        Mean time between failures (number in seconds or :class:`Distribution`).
    mttr:
        Mean time to repair (number in seconds or :class:`Distribution`).
    mode:
        ``"busy_time"`` (failures occur after accumulating busy processing time)
        or ``"calendar_time"`` (failures occur on wall-clock simulation time).
    preempt:
        If ``True``, an active operation is interrupted immediately on failure
        and resumes its remaining processing time after repair.
    repair_worker:
        Optional :class:`Worker` (or sequence/pool) required to perform repair.
    required_skill:
        Optional skill checked against ``repair_worker``.
    """

    mtbf: Distribution | float
    mttr: Distribution | float
    mode: str = "busy_time"
    preempt: bool = True
    repair_worker: Any = None
    required_skill: str | None = None

    def __post_init__(self) -> None:
        self.mtbf = as_distribution(self.mtbf)
        self.mttr = as_distribution(self.mttr)
        if isinstance(self.mtbf, Constant) and not 0 < self.mtbf.value < float("inf"):
            raise PlantConfigurationError("MTBF must be positive and finite.")
        if isinstance(self.mttr, Constant) and not isfinite(self.mttr.value):
            raise PlantConfigurationError("MTTR must be finite.")
        self.mode = self.mode.casefold()
        if self.mode not in {"busy_time", "calendar_time"}:
            raise PlantConfigurationError("FailureProfile mode must be 'busy_time' or 'calendar_time'.")


@dataclass(eq=False)
class ShiftSchedule:
    """Repeating shift and break calendar in seconds.

    ``windows`` is a list of ``(start, end)`` on-shift intervals within each
    ``cycle_duration`` (default 86,400 s = 24 hours).

    Example: ``ShiftSchedule([(0, 14_400), (16_200, 28_800)])`` models two
    4-hour half-shifts separated by a 30-minute break.
    """

    windows: list[tuple[float, float]]
    cycle_duration: float = 86_400.0
    preempt: bool = False
    name: str = "Shift"

    def __post_init__(self) -> None:
        self.cycle_duration = float(self.cycle_duration)
        if self.cycle_duration <= 0:
            raise PlantConfigurationError("ShiftSchedule cycle_duration must be positive.")
        if not self.windows:
            raise PlantConfigurationError("ShiftSchedule requires at least one (start, end) window.")
        normalized: list[tuple[float, float]] = []
        for start, end in self.windows:
            s, e = float(start), float(end)
            if s < 0 or e <= s or e > self.cycle_duration:
                raise PlantConfigurationError(
                    f"ShiftSchedule window ({s}, {e}) must satisfy 0 <= start < end <= {self.cycle_duration}."
                )
            normalized.append((s, e))
        normalized.sort()
        self.windows = normalized

    def is_on_shift(self, now: float) -> bool:
        """Return ``True`` if simulation time ``now`` falls inside an on-shift window."""
        t_mod = float(now) % self.cycle_duration
        return any(start <= t_mod < end for start, end in self.windows)

    def next_on_shift(self, now: float) -> float:
        """Return the earliest time ``>= now`` when the schedule is on-shift."""
        if self.is_on_shift(now):
            return float(now)
        now_f = float(now)
        cycle_start = (now_f // self.cycle_duration) * self.cycle_duration
        t_mod = now_f - cycle_start
        for start, _ in self.windows:
            if start >= t_mod:
                return cycle_start + start
        return cycle_start + self.cycle_duration + self.windows[0][0]

    def next_off_shift(self, now: float) -> float:
        """Return the next time ``>= now`` when the current on-shift window ends."""
        now_f = float(now)
        cycle_start = (now_f // self.cycle_duration) * self.cycle_duration
        t_mod = now_f - cycle_start
        for start, end in self.windows:
            if start <= t_mod < end:
                return cycle_start + end
        return now_f


@dataclass(eq=False)
class KanbanLoop:
    """Pull-control Kanban card loop between an ``upstream`` and ``downstream`` component."""

    upstream: Any
    downstream: Any
    cards: int
    name: str = field(default="")

    def __post_init__(self) -> None:
        if not isinstance(self.cards, int) or self.cards < 1:
            raise PlantConfigurationError("KanbanLoop cards must be a positive integer.")
        if not self.name:
            self.name = f"Kanban({self.upstream.name} -> {self.downstream.name})"
