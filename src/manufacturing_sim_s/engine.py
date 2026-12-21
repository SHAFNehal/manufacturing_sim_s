"""Isolated, step-able SimPy execution engine used internally by :class:`Plant`."""

from __future__ import annotations

from collections.abc import Generator, Mapping
from copy import copy, deepcopy
from typing import Any

import numpy as np
import simpy

from .components import (
    AGV,
    Buffer,
    Combiner,
    Conveyor,
    Forklift,
    Machine,
    MobileResource,
    Part,
    PhysicalComponent,
    Product,
    ResourcePool,
    Separator,
    Sink,
    Source,
    Worker,
    reset_part_ids,
)
from .distributions import Constant, Distribution, Exponential, Normal, Triangular, Uniform
from .operations import Fleet, Batch
from .equipment import InjectionMolder, MachineCycle, batch_sizes, output_factor
from .stations import Stations, StationCycle
from .belts import BeltClock
from .handling import ASRS, VerticalLift
from .exceptions import RoutingError, SimulationError
from .extensions import Cycle, ProcessingTimeRule, apply_rule
from .metrics import (
    BufferMetrics,
    MachineMetrics,
    MetricsCollector,
    SourceMetrics,
    TimeWeightedValue,
    TransporterMetrics,
    WorkerMetrics,
)
from .policies import FailureProfile, KanbanLoop
from .routing import DynamicRoute, RouteDecision


def _expected_time(dist: Distribution) -> float:
    """Return an analytic expected value for SPT queue priority ordering."""
    if isinstance(dist, Constant):
        return float(dist.value)
    if isinstance(dist, Uniform):
        return 0.5 * (dist.low + dist.high)
    if isinstance(dist, Normal):
        return float(dist.mean)
    if isinstance(dist, Exponential):
        return float(dist.mean)
    if isinstance(dist, Triangular):
        return (dist.low + dist.mode + dist.high) / 3.0
    return 0.0


class SimulationEngine:
    """Create and execute all transient state for one Plant run.

    Supports both one-shot execution via :meth:`run` and step-by-step execution
    via :meth:`start`, :meth:`step_until`, :meth:`step_next_event`, and
    :meth:`finish` for interactive visualization and RL environments.
    """

    def __init__(
        self,
        plant: Any,
        duration: float,
        seed: int | None = None,
        event_log: bool = False,
        *,
        warm_up: float = 0.0,
        record_traces: bool = True,
        external_rl_control: bool = False,
    ) -> None:
        self.plant = plant
        self.duration = float(duration)
        self.warm_up = float(warm_up)
        self.seed = seed
        self.event_log_enabled = bool(event_log)
        self.record_traces = bool(record_traces)
        self.external_rl_control = bool(external_rl_control)
        self.pending_decision: dict[str, Any] | None = None
        self.env = simpy.Environment()

        # Independent subsystem RNG streams for Common Random Numbers (CRN).
        seed_seq = np.random.SeedSequence(seed)
        child_seeds = seed_seq.spawn(5)
        self.rng_arrivals = np.random.default_rng(child_seeds[0])
        self.rng_processing = np.random.default_rng(child_seeds[1])
        self.rng_routing = np.random.default_rng(child_seeds[2])
        self.rng_failures = np.random.default_rng(child_seeds[3])
        self.rng = np.random.default_rng(child_seeds[4])

        self.metrics = MetricsCollector(
            event_log_enabled=self.event_log_enabled,
            record_traces=self.record_traces,
        )
        self.parts: list[Part] = []
        self.completed: list[Part] = []
        self.scrapped: list[Part] = []
        self.worker_resources: dict[Worker, simpy.Resource] = {}
        self._labor_started: dict[Worker, float] = {}
        self.transporter_resources: dict[AGV | Forklift, simpy.Resource] = {}
        self.machine_resources: dict[Machine, simpy.PriorityResource] = {}
        self.machine_free_slots: dict[Machine, list[int]] = {}
        self.processing_rules: dict[tuple[Machine, int], ProcessingTimeRule] = {}
        self.completed_cycles: dict[tuple[Machine, int], int] = {}
        self.machine_last_product: dict[Machine, list[str | None]] = {}
        self.machine_busy_ttf: dict[tuple[Machine, int], float] = {}
        self.machine_down: dict[Machine, bool] = {}
        self.machine_repaired_event: dict[Machine, simpy.events.Event] = {}
        self._failure_ticks = set()
        self.machine_active_procs: dict[Machine, set[simpy.events.Process]] = {}
        self.belts = {}
        self.shuttles = {}
        self.conveyor_resources: dict[Conveyor, simpy.Resource | None] = {}
        self.combiner_staging: dict[Combiner, dict[str, list[Part]]] = {}
        self.buffer_spaces: dict[Buffer, simpy.Container | None] = {}
        self.conwip_tokens: simpy.Container | None = None
        self.kanban_tokens: dict[KanbanLoop, simpy.Container] = {}
        self.positions: dict[PhysicalComponent, tuple[float, float]] = {}
        self.preacquired_machines: dict[Part, tuple[Machine, Any, int]] = {}
        self.buffer_entry_times: dict[tuple[Part, Buffer], float] = {}
        self._pool_rr: dict[ResourcePool, int] = {}
        self._pending_batches = {}
        self._activity_tokens: dict[MobileResource, int] = {}
        self._resource_freed: simpy.events.Event = self.env.event()
        self._queue_seq = 0
        self._started = False
        self._finished = False
        self.rules = plant.operations
        self.stations = Stations(self)
        self.default_cycle = MachineCycle()
        self.metrics.station_events = self.stations.events
        self.batches = dict(self.rules.batches)
        for m in plant.components:
            if isinstance(m, Machine):
                sizes = batch_sizes(m.equipment)
                if sizes[1] > 1:
                    self.batches[m.name] = Batch(*sizes)
        self.fleet = Fleet(self.env, self.rules, self.metrics)
        self.rng_quality = np.random.default_rng(seed_seq.spawn(1)[0])
        self.extensions = getattr(plant, "extension_hooks", {})
        self.rng_extensions = np.random.default_rng(seed_seq.spawn(1)[0])
        self.batch_queues = {}
        self.held_cards = {}
        self.next_service = {}
        self._initialize_runtime()
        self.production = None
        if plant.production_plan or any(getattr(c, "arrival_plan", None) for c in plant.components):
            from .production import Production
            self.production = Production(self, [np.random.default_rng(s) for s in seed_seq.spawn(2)])
        self.metrics.production = self.production

    def _initialize_runtime(self) -> None:
        reset_part_ids()
        if self.plant.conwip_limit is not None:
            self.conwip_tokens = simpy.Container(
                self.env,
                capacity=self.plant.conwip_limit,
                init=self.plant.conwip_limit,
            )
        for loop in self.plant.kanban_loops:
            self.kanban_tokens[loop] = simpy.Container(
                self.env, capacity=loop.cards, init=loop.cards
            )

        for component in self.plant.components:
            self.positions[component] = component.center
            if isinstance(component, Worker):
                self.worker_resources[component] = simpy.Resource(self.env, capacity=1)
                self.metrics.workers[component.name] = WorkerMetrics()
            elif isinstance(component, (AGV, Forklift)):
                self.transporter_resources[component] = simpy.Resource(self.env, capacity=1)
                self.metrics.transporters[component.name] = TransporterMetrics()
            elif isinstance(component, Machine):
                self.machine_resources[component] = simpy.PriorityResource(
                    self.env, capacity=component.capacity
                )
                self.machine_free_slots[component] = list(range(component.capacity))
                if component.processing_rule is not None:
                    for slot in range(component.capacity):
                        self.processing_rules[component, slot] = deepcopy(component.processing_rule)
                        self.completed_cycles[component, slot] = 0
                self.machine_last_product[component] = [None] * component.capacity
                self.machine_down[component] = False
                self.machine_repaired_event[component] = self.env.event()
                self.machine_repaired_event[component].succeed()
                self.machine_active_procs[component] = set()
                if component.failure_profile and component.failure_profile.mode == "busy_time":
                    for slot in range(component.capacity):
                        self.machine_busy_ttf[component, slot] = self._uptime(component)
                self.metrics.machines[component.name] = MachineMetrics.for_capacity(
                    component.capacity
                )
                if isinstance(component, Combiner):
                    self.combiner_staging[component] = {
                        name: [] for name in component.recipe
                    }
            elif isinstance(component, Conveyor):
                self.belts[component] = BeltClock(self, component)
                self.conveyor_resources[component] = (
                    None
                    if component.capacity is None
                    else simpy.Resource(self.env, capacity=component.capacity)
                )
            elif isinstance(component, Buffer):
                if isinstance(component, ASRS):
                    self.shuttles[component] = simpy.Resource(self.env)
                tracker = TimeWeightedValue(capacity=component.capacity)
                self.metrics.buffers[component.name] = BufferMetrics(tracker)
                self.buffer_spaces[component] = (
                    None
                    if component.capacity is None
                    else simpy.Container(
                        self.env,
                        capacity=component.capacity,
                        init=component.capacity,
                    )
                )
            elif isinstance(component, Source):
                self.metrics.sources[component.name] = SourceMetrics()

    # ------------------------------------------------------------------
    # Step-able lifecycle API
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Schedule initial source, cutoff, warm-up, and calendar-failure processes."""
        if self._started:
            return
        self._started = True
        sources = [item for item in self.plant.components if isinstance(item, Source)]
        self.env.process(self._mark_scheduled_cutoff())
        if self.warm_up > 0:
            self.env.process(self._handle_warmup())
        if self.production:
            self.production.start(sources)
        else:
            for source in sources:
                self.env.process(self._generate(source))
        for component in self.plant.components:
            if (
                isinstance(component, Machine)
                and component.failure_profile is not None
                and component.failure_profile.mode == "calendar_time"
            ):
                self.env.process(self._calendar_failure_loop(component, component.failure_profile))

    @property
    def is_finished(self) -> bool:
        """Return whether the SimPy event queue is empty."""
        return self._finished or (self._started and not self.env._queue)

    def step_next_event(self) -> float | None:
        """Process the next scheduled SimPy event and return current time, or None if done."""
        if not self._started:
            self.start()
        if not self.env._queue:
            self._finished = True
            return None
        self.env.step()
        if not self.env._queue:
            self._finished = True
        return float(self.env.now)

    def step_until(self, until: float) -> float:
        """Advance the simulation up to ``until`` seconds (or completion)."""
        if not self._started:
            self.start()
        target = float(until)
        if target > self.env.now and self.env._queue:
            self.env.run(until=target)
        if not self.env._queue:
            self._finished = True
        return float(self.env.now)

    def step_to_decision(self) -> dict[str, Any] | None:
        """Advance event-by-event until an external RL decision is requested or simulation ends."""
        if not self._started:
            self.start()
        while self.pending_decision is None and self.env._queue:
            self.env.step()
        if self.pending_decision is None and not self.env._queue:
            self._finished = True
        return self.pending_decision

    def apply_decision(self, action: Any) -> None:
        """Supply the chosen action to the currently paused external RL decision."""
        if self.pending_decision is None:
            raise SimulationError("No pending RL decision to apply.")
        decision = self.pending_decision
        self.pending_decision = None
        candidates = decision["candidates"]
        if isinstance(action, (int, np.integer)):
            chosen = candidates[int(action) % len(candidates)]
        elif action in candidates:
            chosen = action
        else:
            chosen = candidates[0]
        self.metrics.log_decision(
            self.env.now,
            decision["type"],
            chosen=chosen.name,
            valid=[c.name for c in candidates],
            part_id=decision.get("part_id"),
        )
        ev = decision["event"]
        if not ev.triggered:
            ev.succeed(chosen)

    def finish(self) -> Any:
        """Drain all remaining events and return a :class:`SimulationResult`."""
        if not self._started:
            self.start()
        self.env.run()
        self._finished = True
        return self.build_result()

    def run(self) -> Any:
        """Run source processes until the event queue drains."""
        return self.finish()

    def state_snapshot(self) -> dict[str, Any]:
        """Return a lightweight dictionary describing live plant state at ``env.now``."""
        return {
            "time": float(self.env.now),
            "wip": float(self.metrics.wip.value),
            "units_produced": len(self.completed),
            "units_scrapped": len(self.scrapped),
            "machines": {
                name: {
                    "state": m.state_timeline[-1][1],
                    "slot_states": [tl[-1][1] for tl in m.slot_timelines],
                    "queue_length": float(m.queue.value),
                }
                for name, m in self.metrics.machines.items()
            },
            "buffers": {
                name: {
                    "occupancy": float(b.occupancy.value),
                    "capacity": b.occupancy.capacity,
                }
                for name, b in self.metrics.buffers.items()
            },
            "positions": {comp.name: pos for comp, pos in self.positions.items()},
        }

    def build_result(self) -> Any:
        """Finalize time-weighted metrics and construct :class:`SimulationResult`."""
        elapsed = float(self.env.now)
        # When SimPy has exhausted all events, no held part can make further progress.
        self.metrics.stalls = [
            f"{p.part_id} at {p.current_location.name}" for p in self.parts if self.is_finished
            if p.completion_time is None and p.scrapped_time is None
            and "_consumed_at" not in p.attributes
        ]
        if self.metrics.stalls:
            self.metrics.log(elapsed, "possible_deadlock", parts=self.metrics.stalls)
        self.metrics.wip.finalize(elapsed, record_timeline=self.record_traces)
        for machine in self.machine_resources:
            values = self.metrics.machines[machine.name]
            schedule = machine.shift_schedule or self.plant.shift_schedule
            if schedule:
                values.apply_calendar(schedule, elapsed)
            values.queue.finalize(elapsed, record_timeline=self.record_traces)
        for values in self.metrics.buffers.values():
            values.occupancy.finalize(elapsed, record_timeline=self.record_traces)
        from .results import SimulationResult

        # A step_until snapshot can land inside a staffed operation. Credit
        # elapsed work on a copy so resuming still posts the full segment once.
        metrics = self.metrics
        if not self.is_finished:
            metrics = copy(self.metrics)
            metrics.workers = {name: copy(stats) for name, stats in self.metrics.workers.items()}
            for worker, start in self._labor_started.items():
                seconds = max(0, elapsed - max(self.warm_up, start))
                stats = metrics.workers[worker.name]
                stats.operating_time += seconds
                stats.active_time += seconds

        return SimulationResult(
            plant=self.plant,
            scheduled_duration=self.duration,
            elapsed_time=elapsed,
            warm_up=self.warm_up,
            seed=self.seed,
            parts=self.parts,
            completed_parts=self.completed,
            scrapped_parts=self.scrapped,
            metrics=metrics,
            event_log_enabled=self.event_log_enabled,
            simpy_environment=self.env,
            simpy_resources={
                "machines": self.machine_resources,
                "workers": self.worker_resources,
                "transporters": self.transporter_resources,
                "buffer_spaces": self.buffer_spaces,
            },
        )

    # ------------------------------------------------------------------
    # Deadlock-free atomic multi-resource coordination
    # ------------------------------------------------------------------

    def _notify_resource_freed(self) -> None:
        event = self._resource_freed
        self._resource_freed = self.env.event()
        if not event.triggered:
            event.succeed()

    def _acquire_resources(
        self, resources: list[simpy.Resource]
    ) -> Generator[Any, Any, list[tuple[simpy.Resource, simpy.resources.resource.Request]]]:
        """Atomically acquire one or more SimPy resources without hold-and-wait deadlocks."""
        unique: list[simpy.Resource] = []
        seen: set[int] = set()
        for res in resources:
            if id(res) not in seen:
                seen.add(id(res))
                unique.append(res)

        if len(unique) == 1:
            res = unique[0]
            req = res.request()
            yield req
            return [(res, req)]

        while True:
            if all(res.count < res.capacity for res in unique):
                acquired = [(res, res.request()) for res in unique]
                for _, req in acquired:
                    yield req
                return acquired
            yield self._resource_freed

    def _release_resources(
        self, acquired: list[tuple[simpy.Resource, simpy.resources.resource.Request]]
    ) -> None:
        for res, req in acquired:
            res.release(req)
        self._notify_resource_freed()

    # ------------------------------------------------------------------
    # Scheduled cutoff, warm-up, and calendar-time failures
    # ------------------------------------------------------------------

    def _handle_warmup(self) -> Generator[Any, Any, None]:
        yield self.env.timeout(self.warm_up)
        self.metrics.reset_for_warmup(self.env.now)
        self.completed = []
        self.scrapped = []
        if self.production:
            self.production.archive.extend(
                p for p in self.parts if p.completion_time is not None or p.scrapped_time is not None
                or "_consumed_at" in p.attributes)
        self.parts = [
            part
            for part in self.parts
            if part.completion_time is None
            and part.scrapped_time is None
            and "_consumed_at" not in part.attributes
        ]

    def _mark_scheduled_cutoff(self) -> Generator[Any, Any, None]:
        """Keep the clock open through the schedule and mark inactive Machine slots IDLE."""
        yield self.env.timeout(self.duration)
        if self.production:
            self.production.cutoff.succeed()
        for values in self.metrics.machines.values():
            for slot_idx, slot_tl in enumerate(values.slot_timelines):
                if slot_tl[-1][1] == "STARVED":
                    values.set_slot_state(slot_idx, self.env.now, "IDLE")

    def _set_slot_state(
        self, values: MachineMetrics, slot_index: int, state: str
    ) -> None:
        """Record a Machine slot state, translating post-cutoff starvation to IDLE."""
        if state == "STARVED" and self.env.now >= self.duration:
            state = "IDLE"
        values.set_slot_state(slot_index, self.env.now, state)

    def _no_drainable_work(self) -> bool:
        """Do not keep scheduling failures for a plant left with incomplete batches."""
        # A shortage or blocked transfer can leave only failure clocks on the
        # event queue. A new breakdown cannot make that work progress.
        if self.env.now >= self.duration and all(event in self._failure_ticks
                                                 for _, _, _, event in self.env._queue):
            return True
        waiting = sum(len(queue) for (machine, _), queue in self.batch_queues.items()
                      if len(queue) < self.batches[machine.name].minimum)
        waiting += sum(len(q) for staging in self.combiner_staging.values() for q in staging.values())
        return self.metrics.wip.value <= waiting

    def _calendar_failure_loop(
        self, machine: Machine, profile: FailureProfile
    ) -> Generator[Any, Any, None]:
        values = self.metrics.machines[machine.name]
        while True:
            ttf = self._uptime(machine)
            if self.env.now + ttf >= self.duration and self._no_drainable_work():
                return
            tick = self.env.timeout(ttf)
            self._failure_ticks.add(tick)
            yield tick
            self._failure_ticks.remove(tick)
            if self.env.now >= self.duration and self._no_drainable_work():
                return
            self.machine_down[machine] = True
            self.machine_repaired_event[machine] = self.env.event()
            if profile.preempt:
                for proc in list(self.machine_active_procs[machine]):
                    if proc.is_alive:
                        proc.interrupt("breakdown")
            else:
                while self.machine_active_procs[machine]:
                    yield self._resource_freed
            free_snapshot = list(self.machine_free_slots[machine])
            for slot_idx in free_snapshot:
                self._set_slot_state(values, slot_idx, "DOWN")
            down_start = self.env.now
            yield from self._perform_repair_work(machine, profile)
            values.down_time += (self.env.now - down_start) * len(free_snapshot)
            self.machine_down[machine] = False
            ev = self.machine_repaired_event[machine]
            if not ev.triggered:
                ev.succeed()
            for slot_idx in self.machine_free_slots[machine]:
                self._set_slot_state(values, slot_idx, "STARVED")

    def _uptime(self, machine):
        value = float(machine.failure_profile.mtbf.sample(self.rng_failures))
        if not 0 < value < float("inf"):
            raise SimulationError(f"{machine.name} needs positive finite time between failures.")
        return value

    def _staff_station(self, assignment, machine, part=None, skill=None, schedule=None):
        """Claim a qualified on-shift pool member or a complete fixed crew."""
        if assignment is None:
            return [], []
        pool = isinstance(assignment, ResourcePool)
        people = assignment.resources if pool else (
            [assignment] if isinstance(assignment, Worker) else list(assignment))
        calendars = {w: w.shift_schedule or self.plant.shift_schedule for w in people}
        for _ in range(10000):
            now = self.env.now
            if schedule and not schedule.is_on_shift(now):
                yield self.env.timeout(schedule.next_on_shift(now) - now)
                continue
            if pool:
                chosen, pair = yield from self._acquire_from_pool(
                    assignment, machine.center, part, staffed=True, skill=skill)
                crew, acquired = [chosen], [pair]
            else:
                closed = [c for c in calendars.values() if c and not c.is_on_shift(now)]
                if closed:
                    yield self.env.timeout(max(c.next_on_shift(now) for c in closed) - now)
                    continue
                crew = people
                acquired = yield from self._acquire_resources([self.worker_resources[w] for w in crew])
            shifts = [calendars[w] for w in crew] + [schedule]
            if all(not c or c.is_on_shift(self.env.now) for c in shifts):
                for w in crew:
                    self._activity_tokens[w] = self._activity_tokens.get(w, 0) + 1
                yield self.env.all_of([self.env.process(
                    self._move_worker(w, machine.center, loaded=False, part=part) if part else
                    self._move_worker_raw(w, machine.center, loaded=False)) for w in crew])
                if part and self.machine_down.get(machine):
                    self._release_resources(acquired)
                    yield self.machine_repaired_event[machine]
                    continue
                if all(not c or c.is_on_shift(self.env.now) for c in shifts):
                    return crew, acquired
            self._release_resources(acquired)
        raise SimulationError(f"No common shift for the crew at {machine.name}.")

    def _finish_staff(self, crew, acquired):
        for worker in crew:
            self._schedule_home_return(worker)
        if acquired:
            self._release_resources(acquired)

    def _perform_repair_work(self, machine, profile):
        crew, acquired = yield from self._staff_station(
            profile.repair_worker, machine, skill=profile.required_skill)
        mttr = float(profile.mttr.sample(self.rng_failures))
        if not 0 <= mttr < float("inf"):
            raise SimulationError(f"Invalid repair duration for {machine.name}.")
        if mttr:
            yield from self._work_for(crew, mttr)
        self._finish_staff(crew, acquired)

    def _station_open(self, machine, slot, part, schedules):
        values = self.metrics.machines[machine.name]
        for _ in range(10000):
            start = self.env.now
            closed = [c for c in schedules if c and not c.is_on_shift(start)]
            if closed:
                self._set_slot_state(values, slot, "OFF_SHIFT")
                yield self.env.timeout(max(c.next_on_shift(start) for c in closed) - start)
                self._add_wait(part, "off_shift", self.env.now - start, machine.name)
            elif self.machine_down[machine]:
                self._set_slot_state(values, slot, "DOWN")
                yield self.machine_repaired_event[machine]
                self._add_wait(part, "breakdown", self.env.now - start, machine.name)
            else:
                return
        raise SimulationError(f"No common operating window at {machine.name}.")

    # ------------------------------------------------------------------
    # Queue priority & Kanban helpers
    # ------------------------------------------------------------------

    def _queue_priority(self, machine: Machine, part: Part) -> tuple[float, int]:
        self._queue_seq += 1
        seq = self._queue_seq
        rule = machine.queue_discipline
        priority = self.extensions.get(("queue", machine))
        if priority:
            return priority(priority=part.priority, arrival=part.created_time, now=self.env.now,
                            duration=_expected_time(machine.time_for(part.product.name))), seq
        if rule == "FIFO":
            return (0.0, seq)
        if rule == "LIFO":
            return (0.0, -seq)
        if rule == "SPT":
            return (_expected_time(machine.time_for(part.product.name)), seq)
        if rule == "EDD":
            due = part.due_time if part.due_time is not None else float("inf")
            return (due, seq)
        if rule == "PRIORITY":
            return (-float(part.priority), seq)
        return (0.0, seq)

    def _acquire_kanban_upstream(self, component, held):
        for loop, container in self.kanban_tokens.items():
            if loop.upstream is component and loop not in held:
                yield container.get(1)
                held.add(loop)

    def _return_cards(self, part, component=None):
        held = self.held_cards.get(part, set())
        for loop in list(held):
            if component is None or loop.downstream is component:
                self.kanban_tokens[loop].put(1)
                held.remove(loop)
        if not held:
            self.held_cards.pop(part, None)

    # ------------------------------------------------------------------
    # Arrivals & routing
    # ------------------------------------------------------------------

    def _products_for_source(self, source: Source) -> tuple[list[Product], list[float]]:
        inferred = [
            product
            for product in self.plant.products
            if next(
                (item for item in product.route if isinstance(item, PhysicalComponent)),
                None,
            )
            is source
        ]
        selection: list[Product]
        weights: list[float]
        if source.products is None:
            selection = inferred
            weights = [1.0] * len(selection)
        elif isinstance(source.products, (Product, str)):
            selection = [self._resolve_product(source.products)]
            weights = [1.0]
        elif isinstance(source.products, Mapping):
            selection = [self._resolve_product(item) for item in source.products]
            weights = [float(value) for value in source.products.values()]
        else:
            selection = [self._resolve_product(item) for item in source.products]
            weights = [1.0] * len(selection)
        if source.product_mix:
            selection = [self._resolve_product(item) for item in source.product_mix]
            weights = [float(value) for value in source.product_mix.values()]
        if not selection:
            raise SimulationError(f"Source {source.name} has no Product assigned or routed from it.")
        if any(value < 0 for value in weights) or sum(weights) <= 0:
            raise SimulationError(f"Source {source.name} product mix weights must be nonnegative.")
        probabilities = np.asarray(weights, dtype=float)
        probabilities /= probabilities.sum()
        return selection, probabilities.tolist()

    def _resolve_product(self, value: Product | str) -> Product:
        if isinstance(value, Product):
            return value
        matches = [product for product in self.plant.products if product.name == value]
        if len(matches) != 1:
            raise SimulationError(f"Product name {value!r} is not uniquely configured.")
        return matches[0]

    def _generate(self, source: Source) -> Generator[Any, Any, None]:
        # Explicit orders replace the arrival stream only at their source.
        catalog = {p.name: p for p in self.plant.products if p.route[0] is source}
        orders = [[o, o.quantity] for o in self.rules.orders if o.product in catalog]
        if not orders:
            products, probabilities = self._products_for_source(source)
        stock = self.rules.stock.get(source.name)
        if stock:
            supply = simpy.Container(self.env, init=stock.initial)
            outstanding = False
            delivered = self.env.event()

            def log(action):
                self.metrics.inventory.append(dict(time=self.env.now, source=source.name,
                                                   action=action, stock=supply.level))

            def restock():
                nonlocal outstanding, delivered
                yield self.env.timeout(stock.lead_time)
                yield supply.put(stock.lot)
                outstanding = False
                log("received")
                delivered.succeed()
                delivered = self.env.event()

            def check_stock():
                nonlocal outstanding
                if not outstanding and supply.level <= stock.reorder_point + stock.safety_stock:
                    outstanding = True
                    log("ordered")
                    if self.env.now + stock.lead_time < self.duration:
                        self.env.process(restock())

            log("initial")
            check_stock()
        order = None
        source_metrics = self.metrics.sources[source.name]
        while self.env.now < self.duration:
            if orders:
                release = min(o.release for o, _ in orders)
                if release >= self.duration:
                    return
                if release > self.env.now:
                    yield self.env.timeout(release - self.env.now)
            source_metrics.batches_released += 1
            for _ in range(1 if orders else source.batch_size):
                if stock and not supply.level:
                    log("stockout")
                    # Wait for material before consuming a shared release token.
                    yield delivered
                if self.conwip_tokens is not None:
                    yield self.conwip_tokens.get(1)
                    if self.env.now >= self.duration:
                        self.conwip_tokens.put(1)
                        return
                cards = set()
                yield from self._acquire_kanban_upstream(source, cards)
                if self.env.now >= self.duration:
                    return
                if stock:
                    yield supply.get(1)
                    log("issued")
                    check_stock()
                if orders:
                    line = min((row for row in orders if row[0].release <= self.env.now),
                               key=lambda row: (-row[0].priority, row[0].due))
                    order = line[0]
                    product = catalog[order.product]
                    width = output_factor(product.route)
                    claimed = min(line[1], width)
                    line[1] -= claimed
                    if not line[1]:
                        orders.remove(line)
                else:
                    routing = self.extensions.get(("routing", source))
                    selection = (routing(released=source_metrics.units_released, routes=len(products),
                                         now=self.env.now, random=self.rng_extensions.random())
                                 if routing else self.rng_arrivals.choice(len(products), p=probabilities))
                    product = products[int(selection)]
                source_metrics.units_released += 1
                source_metrics.product_mix[product.name] = (
                    source_metrics.product_mix.get(product.name, 0) + 1
                )
                due_time = (
                    float(self.env.now) + float(product.due_time_offset)
                    if product.due_time_offset is not None
                    else None
                )
                part = Part(
                    product=product,
                    created_time=self.env.now,
                    current_location=source,
                    attributes=dict(product.attributes),
                    priority=int(product.priority),
                    due_time=due_time,
                )
                if cards:
                    self.held_cards[part] = cards
                if order:
                    self.metrics.ordered_parts.append(part)
                    part.priority, part.due_time = order.priority, order.due
                    part.attributes["order"] = order.name
                    if width > 1:
                        part.attributes["_targets"] = [None] * claimed
                part.route_index = product.route.index(source)
                if self.record_traces:
                    part.record(self.env.now, "created", resource=source.name, product=product.name)
                self.metrics.log(
                    self.env.now,
                    "created",
                    part_id=part.part_id,
                    product=product.name,
                    resource=source.name,
                )
                self.parts.append(part)
                self.metrics.wip.update(
                    self.env.now,
                    self.metrics.wip.value + 1,
                    record_timeline=self.record_traces,
                )
                self.env.process(self._flow(part))
            if order:
                if not orders:
                    return
                continue
            delay = source.arrivals.sample(self.rng_arrivals)
            if delay <= 0:
                raise SimulationError(
                    f"Source {source.name} sampled a nonpositive interarrival time; use a positive value."
                )
            if self.env.now + delay >= self.duration:
                return
            yield self.env.timeout(delay)

    def _resolve_next_gen(
        self, part: Part
    ) -> Generator[Any, Any, tuple[PhysicalComponent | None, int]]:
        """Resolve the next hop, yielding if an external RL DynamicRoute decision is required."""
        route = part.product.route
        override = part.attributes.pop("_route_override", None)
        if override is not None:
            candidates = [i for i, candidate in enumerate(route) if candidate is override]
            if not candidates:
                raise RoutingError(
                    f"Structured route continuation {override.name} is absent from Product route."
                )
            return override, candidates[-1]
        index = part.route_index + 1
        if index >= len(route):
            raise RoutingError(
                f"Part {part.part_id} reached the end of Product {part.product.name} route "
                "without reaching a Sink."
            )
        item = route[index]
        if isinstance(item, PhysicalComponent):
            return item, index
        if not isinstance(item, RouteDecision):
            raise RoutingError(f"Unsupported route item {type(item).__name__}.")

        if isinstance(item, DynamicRoute):
            if item.policy is not None and callable(getattr(item.policy, "select_action", None)):
                destination = item.policy.select_action(
                    self.state_snapshot(),
                    item.candidates,
                    {"part": part, "route": item.name},
                )
                if destination not in item.candidates:
                    destination = item.candidates[0]
                self.metrics.log_decision(
                    self.env.now,
                    "dynamic_route",
                    route=item.name,
                    chosen=destination.name,
                    valid=[c.name for c in item.candidates],
                    part_id=part.part_id,
                )
            elif self.external_rl_control:
                ev = self.env.event()
                self.pending_decision = {
                    "type": "dynamic_route",
                    "route": item.name,
                    "candidates": list(item.candidates),
                    "part_id": part.part_id,
                    "event": ev,
                }
                destination = yield ev
            else:
                destination = item.choose(part, self.rng_routing)
            if item.continuations and destination in item.continuations:
                part.attributes["_route_override"] = item.continuations[destination]
        else:
            destination = item.choose(part, self.rng_routing)

        if destination is None:
            return None, index
        candidates = [i for i, candidate in enumerate(route) if candidate is destination]
        if not candidates:
            raise RoutingError(
                f"Structured route chose {destination.name}, which is absent from Product route."
            )
        forward = [i for i in candidates if i > index]
        if destination is part.current_location:
            destination_index = part.route_index
        elif forward:
            destination_index = forward[0]
        else:
            destination_index = candidates[-1]
        return destination, destination_index

    def _flow(self, part: Part) -> Generator[Any, Any, None]:
        pending: tuple[PhysicalComponent | None, int] | None = None
        buffer_reserved = False
        while True:
            current = part.current_location
            if isinstance(current, Sink):
                self._complete(part, current)
                return
            if self.kanban_tokens and not isinstance(current, Source):
                yield from self._acquire_kanban_upstream(current, self.held_cards.setdefault(part, set()))
            if isinstance(current, Combiner) and part.product is not self._resolve_product(current.output_product):
                assembled = self._stage_at_combiner(part, current)
                if assembled is None:
                    return
                part = assembled
                pending, buffer_reserved = yield from self._process_machine(part, current)
            elif isinstance(current, Separator):
                pending, buffer_reserved = yield from self._process_machine(part, current)
                if self._spawn_separator_outputs(part, current, pending):
                    return
            elif isinstance(current, Machine):
                pending, buffer_reserved = yield from self._process_machine(part, current)
                if (isinstance(current.equipment, InjectionMolder) and current.equipment.cavities > 1
                        and self._spawn_separator_outputs(part, current, pending)):
                    return
            elif isinstance(current, Conveyor):
                pending, buffer_reserved = yield from self._process_conveyor(part, current)
            else:
                pending = yield from self._resolve_next_gen(part)
                buffer_reserved = False
                destination, _ = pending
                if isinstance(destination, Buffer):
                    buffer_reserved = yield from self._reserve_buffer(part, destination)
                elif (isinstance(current, Buffer) and isinstance(destination, Machine)
                      and not isinstance(destination, Combiner)
                      and destination.name not in self.batches):
                    # Assembly and batch slots belong to complete groups, never individual inputs.
                    yield from self._reserve_machine_from_buffer(part, current, destination)
            destination, destination_index = pending
            if destination is None:
                self._scrap(part)
                return
            if destination is current:
                if self.record_traces:
                    part.record(self.env.now, "rework", resource=current.name)
                self.metrics.log(
                    self.env.now,
                    "rework",
                    part_id=part.part_id,
                    product=part.product.name,
                    resource=current.name,
                )
                continue
            if isinstance(current, ASRS):
                yield from self._shuttle(part, current, "retrieve")
            yield from self._transport(part, current, destination)
            self._return_cards(part, current)
            part.current_location = destination
            part.route_index = destination_index
            if isinstance(destination, Buffer):
                if not buffer_reserved:
                    yield from self._reserve_buffer(part, destination)
                if isinstance(destination, ASRS):
                    yield from self._shuttle(part, destination, "store")
                tracker = self.metrics.buffers[destination.name].occupancy
                tracker.update(
                    self.env.now, tracker.value + 1, record_timeline=self.record_traces
                )
                self.buffer_entry_times[(part, destination)] = float(self.env.now)
                if self.record_traces:
                    part.record(self.env.now, "buffer_enter", resource=destination.name)
                self.metrics.log(
                    self.env.now,
                    "buffer_enter",
                    part_id=part.part_id,
                    product=part.product.name,
                    resource=destination.name,
                    queue_value=tracker.value,
                )

    def _stage_at_combiner(self, part: Part, combiner: Combiner) -> Part | None:
        if self.production and part.attributes.get("_unit") in self.production.failed:
            self.production.recover(part)
            return None
        staging = self.combiner_staging[combiner]
        if part.product.name not in staging:
            raise SimulationError(
                f"Combiner {combiner.name} received unexpected Product {part.product.name!r}."
            )
        staging[part.product.name].append(part)
        kit = part.attributes.get("_kit")
        consumed: list[Part] = []
        for name, qty in combiner.recipe.items():
            matches = [p for p in staging[name] if p.attributes.get("_kit") == kit][:qty]
            if len(matches) < qty:
                return None
            consumed.extend(matches)
        for item in consumed:
            staging[item.product.name].remove(item)
        if self.conwip_tokens is not None and len(consumed) > 1:
            self.conwip_tokens.put(len(consumed) - 1)
        for item in consumed:
            self._return_cards(item)
            item.attributes["_consumed_at"] = float(self.env.now)
            if self.record_traces:
                item.record(self.env.now, "combined", resource=combiner.name)
        out_prod = self._resolve_product(combiner.output_product)
        assembled = Part(
            product=out_prod,
            created_time=self.env.now,
            current_location=combiner,
            attributes=dict(out_prod.attributes),
            priority=int(out_prod.priority),
            due_time=(
                float(self.env.now) + float(out_prod.due_time_offset)
                if out_prod.due_time_offset is not None
                else None
            ),
        )
        assembled.attributes["from_parts"] = [p.part_id for p in consumed]
        if kit and self.production:
            assembled.attributes.update(order=part.attributes["order"], lot=part.attributes["lot"],
                                        _kit=self.production.parents[kit], _unit=part.attributes["_unit"])
            assembled.priority, assembled.due_time = part.priority, part.due_time
        assembled.route_index = out_prod.route.index(combiner)
        if self.record_traces:
            assembled.record(
                self.env.now,
                "created",
                resource=combiner.name,
                product=out_prod.name,
                from_parts=[p.part_id for p in consumed],
            )
        self.parts.append(assembled)
        # Net WIP changes by 1 - len(consumed)
        self.metrics.wip.update(
            self.env.now,
            max(0.0, self.metrics.wip.value + 1 - len(consumed)),
            record_timeline=self.record_traces,
        )
        return assembled

    def _spawn_separator_outputs(self, part, separator, pending):
        """Consume the parent once and issue a conversion record for each child."""
        outputs = (separator.outputs if isinstance(separator, Separator)
                   else separator.equipment.cavities)
        same = isinstance(outputs, int)
        if same and pending[0] is None:
            return False
        products = [part.product] * outputs if same else [self._resolve_product(o) for o in outputs]
        self._return_cards(part)
        part.attributes["_consumed_at"] = self.env.now
        if self.record_traces:
            part.record(self.env.now, "separated_consumed", resource=separator.name)
        self.metrics.wip.update(self.env.now, self.metrics.wip.value - 1 + len(products),
                                record_timeline=self.record_traces)
        targets = part.attributes.get("_targets")
        stride = output_factor(part.product.route[part.route_index+1:]) if targets else 1
        legacy = targets and "_unit" not in part.attributes
        if legacy:
            self.metrics.ordered_parts.remove(part)
        for index, product in enumerate(products):
            attrs = dict(product.attributes)
            if same:
                attrs.update({k: v for k, v in part.attributes.items()
                              if not k.startswith("_") and k not in ("stock_lot", "stock_location")})
            for k in ("order", "lot", "_unit", "_kit"):
                if k in part.attributes:
                    attrs[k] = part.attributes[k]
            if targets:
                subset = targets[index * stride:(index + 1) * stride]
                if subset:
                    if stride > 1:
                        attrs["_targets"] = subset
                    if not legacy:
                        unit = subset[0]
                        attrs["_unit"] = unit
                        self.production.kits.setdefault(unit, dict(
                            order=attrs["order"], unit=unit, lot=attrs["lot"], requests=[], ready=self.env.now))
                else:
                    attrs["surplus_for"] = attrs.pop("order")
                    attrs.pop("_unit", None)
            attrs.update(from_parts=[part.part_id], _converted=True)
            child = Part(product, self.env.now, separator, attributes=attrs,
                         priority=part.priority if same else product.priority,
                         due_time=part.due_time if same or product.due_time_offset is None else
                         self.env.now + product.due_time_offset,
                         route_index=part.route_index if same else 0)
            if self.record_traces:
                child.record(self.env.now, "separated", resource=separator.name)
            self.parts.append(child)
            if legacy and "order" in attrs:
                self.metrics.ordered_parts.append(child)
            self.env.process(self._dispatch_separated(child, separator, pending if same else None))
        return True

    def _dispatch_separated(
        self,
        child: Part,
        separator: Separator,
        pending: tuple[PhysicalComponent | None, int] | None,
    ) -> Generator[Any, Any, None]:
        if pending is None:
            pending = yield from self._resolve_next_gen(child)
        destination, destination_index = pending
        if destination is None:
            self._scrap(child)
            return
        buffer_reserved = False
        if isinstance(destination, Buffer):
            buffer_reserved = yield from self._reserve_buffer(child, destination)
        yield from self._transport(child, separator, destination)
        child.current_location = destination
        child.route_index = destination_index
        if isinstance(destination, Buffer):
            if not buffer_reserved:
                yield from self._reserve_buffer(child, destination)
            if isinstance(destination, ASRS):
                yield from self._shuttle(child, destination, "store")
            tracker = self.metrics.buffers[destination.name].occupancy
            tracker.update(self.env.now, tracker.value + 1, record_timeline=self.record_traces)
            self.buffer_entry_times[(child, destination)] = float(self.env.now)
        yield from self._flow(child)

    def _shuttle(self, part, rack, action):
        start = self.env.now
        with self.shuttles[rack].request() as request:
            yield request
            self._add_wait(part, "shuttle", self.env.now - start, rack.name)
            duration = rack.store_time if action == "store" else rack.retrieve_time
            if self.record_traces:
                part.record(self.env.now, action, resource=rack.name, duration=duration)
            self.metrics.log(self.env.now, action, resource=rack.name,
                             part_id=part.part_id, duration=duration)
            yield self.env.timeout(duration)
            part.transport_time += duration

    def _return_lift(self, conveyor, res, req):
        if conveyor.operator:
            acquired = yield from self._call_worker(conveyor.operator, conveyor.center)
        arrived, released = self.belts[conveyor].enter()
        yield arrived
        released.succeed()
        if conveyor.operator:
            self._labor(conveyor.operator, conveyor.transit_time)
            self._release_resources(acquired)
            self._schedule_home_return(conveyor.operator)
        res.release(req)
        self._notify_resource_freed()

    def _process_conveyor(
        self, part: Part, conveyor: Conveyor
    ) -> Generator[Any, Any, tuple[tuple[PhysicalComponent | None, int], bool]]:
        res = self.conveyor_resources[conveyor]
        req = None
        if res is not None:
            wait_start = self.env.now
            req = res.request()
            yield req
            wait = self.env.now - wait_start
            if wait > 0:
                self._add_wait(part, "conveyor", wait, conveyor.name)
        if isinstance(conveyor, VerticalLift):
            start = self.env.now
            if conveyor.operator:
                acquired = yield from self._call_worker(conveyor.operator, conveyor.center)
            yield from self._handle_load(conveyor, conveyor.operator, 1, True)
            part.transport_time += self.env.now - start
        belt = self.belts[conveyor]
        start = self.env.now
        while not belt.ready.triggered:
            yield belt.ready
        self._add_wait(part, "conveyor", self.env.now - start, conveyor.name)
        start = self.env.now
        transit = conveyor.transit_time
        if self.record_traces:
            part.record(self.env.now, "conveyor_enter", resource=conveyor.name, duration=transit)
        arrived, released = belt.enter()
        yield arrived
        self._add_wait(part, "belt_stopped", max(0, self.env.now - start - transit), conveyor.name)
        part.transport_time += transit
        part.travel_distance += conveyor.effective_length
        if isinstance(conveyor, VerticalLift):
            start = self.env.now
            yield from self._handle_load(conveyor, conveyor.operator, 1, False)
            part.transport_time += self.env.now - start
            if conveyor.operator:
                self._labor(conveyor.operator, transit)
                self._release_resources(acquired)
        pending = yield from self._resolve_next_gen(part)
        buffer_reserved = False
        destination, _ = pending
        if isinstance(destination, Buffer):
            buffer_reserved = yield from self._reserve_buffer(part, destination)
        released.succeed()
        if isinstance(conveyor, VerticalLift):
            self.env.process(self._return_lift(conveyor, res, req))
        elif res is not None and req is not None:
            res.release(req)
            self._notify_resource_freed()
        if self.record_traces:
            part.record(self.env.now, "conveyor_exit", resource=conveyor.name)
        return pending, buffer_reserved

    def _reserve_buffer(self, part: Part, buffer: Buffer) -> Generator[Any, Any, bool]:
        spaces = self.buffer_spaces[buffer]
        if spaces is None:
            return False
        start = self.env.now
        yield spaces.get(1)
        wait = self.env.now - start
        if wait > 0:
            self._add_wait(part, "buffer", wait, buffer.name)
        return True

    def _reserve_machine_from_buffer(
        self, part: Part, buffer: Buffer, machine: Machine
    ) -> Generator[Any, Any, None]:
        """Keep a Part in an explicit Buffer until a Machine slot is available."""
        resource = self.machine_resources[machine]
        request = resource.request(priority=self._queue_priority(machine, part))
        start = self.env.now
        yield request
        slot_index = self.machine_free_slots[machine].pop(0)
        wait = self.env.now - start
        if wait:
            self._add_wait(part, "machine", wait, machine.name)
        self.preacquired_machines[part] = (machine, request, slot_index)

    def _leave_buffer(self, part: Part, buffer: Buffer) -> None:
        tracker = self.metrics.buffers[buffer.name].occupancy
        tracker.update(
            self.env.now, max(0, tracker.value - 1), record_timeline=self.record_traces
        )
        spaces = self.buffer_spaces[buffer]
        if spaces is not None:
            spaces.put(1)
        entered = self.buffer_entry_times.pop((part, buffer), self.env.now)
        self.metrics.buffers[buffer.name].waits.append(self.env.now - entered)
        if self.record_traces:
            part.record(self.env.now, "buffer_exit", resource=buffer.name)
        self.metrics.log(
            self.env.now,
            "buffer_exit",
            part_id=part.part_id,
            product=part.product.name,
            resource=buffer.name,
            queue_value=tracker.value,
        )

    def _process_machine(
        self, part: Part, machine: Machine
    ) -> Generator[Any, Any, tuple[tuple[PhysicalComponent | None, int], bool]]:
        resource = self.machine_resources[machine]
        values = self.metrics.machines[machine.name]
        batch = self.batches.get(machine.name)
        members = [part]
        if batch:
            # A single leader requests the slot. Followers join at slot acquisition.
            queue = self.batch_queues.setdefault((machine, part.product), [])
            admitted = self.env.event()
            queue.append((part, admitted, self.env.now))
            values.queue.update(self.env.now, values.queue.value + 1, record_timeline=self.record_traces)
            if self.record_traces:
                part.record(self.env.now, "batch_queue_enter", resource=machine.name)
            if len(queue) == batch.minimum:
                queue[0][1].succeed(None)
            group = yield admitted
            if group is not None:
                slot = yield group
                return (yield from self._after_cycle(part, machine, slot))
            yield self.env.timeout(0)
        preacquired = self.preacquired_machines.pop(part, None)
        if preacquired is not None:
            reserved_machine, request, slot_index = preacquired
            if reserved_machine is not machine:
                raise SimulationError(
                    f"Part {part.part_id} reserved {reserved_machine.name} but arrived at {machine.name}."
                )
            values.queue_waits.append(0.0)
        else:
            queued_at = self.env.now
            request = resource.request(priority=self._queue_priority(machine, part))
            queued = not batch and not request.triggered
            if queued:
                values.queue.update(
                    self.env.now, values.queue.value + 1, record_timeline=self.record_traces
                )
                if self.record_traces:
                    part.record(self.env.now, "machine_queue_enter", resource=machine.name)
            yield request
            slot_index = self.machine_free_slots[machine].pop(0)
            queue_wait = self.env.now - queued_at
            if not batch:
                values.queue_waits.append(queue_wait)
            if queued:
                values.queue.update(
                    self.env.now, max(0, values.queue.value - 1), record_timeline=self.record_traces
                )
                if self.record_traces:
                    part.record(self.env.now, "machine_queue_exit", resource=machine.name)
            if queue_wait:
                self._add_wait(part, "machine", queue_wait, machine.name)

        if batch:
            done = self.env.event()
            members = []
            for member, gate, arrival in queue[:batch.maximum]:
                members.append(member)
                values.queue_waits.append(self.env.now - arrival)
                if self.record_traces:
                    member.record(self.env.now, "batch_queue_exit", resource=machine.name)
                if member is not part:
                    gate.succeed(done)
                    self._add_wait(member, "batch", self.env.now - arrival, machine.name)
                else:
                    self._add_wait(member, "batch", queued_at - arrival, machine.name)
            values.queue.update(self.env.now, values.queue.value - len(members),
                                record_timeline=self.record_traces)
            del queue[:len(members)]
            if len(queue) >= batch.minimum:
                queue[0][1].succeed(None)

        service = self.rules.maintenance.get(machine.name)
        key = (machine, slot_index)
        task = StationCycle(self, machine, slot_index, part, members)
        if service and self.env.now >= self.next_service.get(key, service.interval):
            self._set_slot_state(values, slot_index, "DOWN")
            self.metrics.log(self.env.now, "maintenance", resource=machine.name,
                             duration=service.duration)
            yield from task.task("maintenance", service.duration,
                                 self.stations.resources.get(machine.cycle.technician), "DOWN")
            values.services += 1
            values.down_time += service.duration
            self.next_service[key] = self.env.now + service.interval

        schedule = machine.shift_schedule or self.plant.shift_schedule
        yield from self._station_open(machine, slot_index, part, [schedule])
        fp = machine.failure_profile
        if fp and fp.mode == "busy_time" and self.machine_busy_ttf[key] <= 0:
            yield from self._busy_repair(machine, slot_index, part)
            yield from self._station_open(machine, slot_index, part, [schedule])

        # Sequence-dependent setup / changeover
        prev_product = self.machine_last_product[machine][slot_index]
        setup_dist = machine.setup_time_for(prev_product, part.product.name)
        if setup_dist is not None:
            setup_dur = float(setup_dist.sample(self.rng_processing))
            if setup_dur > 0:
                self._set_slot_state(values, slot_index, "WAITING_FOR_WORKER")
                setup_team, setup_acq = yield from self._staff_station(
                    machine.setup_worker, machine, part, schedule=schedule)
                yield from self._station_open(machine, slot_index, part, [schedule])
                self._set_slot_state(values, slot_index, "SETUP")
                if self.record_traces:
                    part.record(
                        self.env.now,
                        "setup_start",
                        resource=machine.name,
                        from_product=prev_product,
                        to_product=part.product.name,
                        duration=setup_dur,
                    )
                yield from self._work_for(setup_team, setup_dur)
                values.setup_time += setup_dur
                self._add_wait(part, "setup", setup_dur, machine.name)
                self._finish_staff(setup_team, setup_acq)
        self.machine_last_product[machine][slot_index] = part.product.name
        yield from task.prepare(prev_product)
        assignment = None if machine.cycle.unattended else machine.worker
        yield from self._station_open(machine, slot_index, part, [schedule])
        worker_wait_start = self.env.now
        if assignment:
            self._set_slot_state(values, slot_index, "WAITING_FOR_WORKER")
        workers, acquired_workers = yield from self._staff_station(
            assignment, machine, part, machine.required_skill, schedule)
        if self.env.now > worker_wait_start:
            self._add_wait(part, "worker", self.env.now - worker_wait_start, machine.name)
        yield from self._station_open(machine, slot_index, part, [schedule] +
                                      [w.shift_schedule or self.plant.shift_schedule for w in workers])

        base_time = machine.time_for(part.product.name).sample(self.rng_processing)
        rule = self.processing_rules.get((machine, slot_index))
        if rule is not None:
            cycle = Cycle(machine.name, part.product.name, slot_index,
                          self.completed_cycles[machine, slot_index], base_time, self.env.now)
            base_time = apply_rule(rule, cycle)
        processing = self.extensions.get(("processing", machine))
        changed = int(prev_product is not None and prev_product != part.product.name)
        if processing:
            base_time = processing(base=base_time, cycles=self.completed_cycles.get(key, 0),
                                   now=self.env.now, slot=slot_index, changed=changed,
                                   random=self.rng_extensions.random())
        stages = task.steps(base_time, workers)
        processing_time = sum(t for _, t in stages)
        self._set_slot_state(values, slot_index, "PROCESSING")
        start = self.env.now
        if self.record_traces:
            part.record(
                start,
                "processing_start",
                resource=machine.name,
                duration=processing_time,
                workers=[worker.name for worker in workers],
            )
        self.metrics.log(
            start,
            "processing_start",
            part_id=part.part_id,
            product=part.product.name,
            resource=machine.name,
            duration=processing_time,
        )

        for member in members[1:]:
            if self.record_traces:
                member.record(start, "processing_start", resource=machine.name, duration=processing_time)
        yield from task.run(stages, workers)
        self._finish_staff(workers, acquired_workers)
        yield from task.finish()

        values.cycles += 1
        self.completed_cycles[key] = self.completed_cycles.get(key, 0) + 1
        values.processed += len(members)
        for member in members[1:]:
            member.processing_time += processing_time
            delay = self.env.now - queued_at - queue_wait - processing_time
            if delay > 1e-9:
                self._add_wait(member, "batch_cycle", delay, machine.name)
            if self.record_traces:
                member.record(self.env.now, "processing_end", resource=machine.name)
        if batch:
            done.succeed(slot_index)
        if self.record_traces:
            part.record(self.env.now, "processing_end", resource=machine.name)
        self.metrics.log(
            self.env.now,
            "processing_end",
            part_id=part.part_id,
            product=part.product.name,
            resource=machine.name,
        )

        maintenance = self.extensions.get(("maintenance", machine))
        if maintenance:
            delay = maintenance(cycles=self.completed_cycles[key], now=self.env.now,
                                slot=slot_index, changed=changed, random=self.rng_extensions.random())
            if delay:
                start_service = self.env.now
                self._set_slot_state(values, slot_index, "DOWN")
                technician = self.extensions.get(("technician", machine))
                if technician:
                    acquired = yield from self._acquire_resources([self.worker_resources[technician]])
                    yield from self._move_worker_raw(technician, machine.center, loaded=False)
                self.metrics.log(self.env.now, "maintenance", resource=machine.name, duration=delay)
                yield from self._work_for([technician] if technician else [], delay)
                if technician:
                    self._release_resources(acquired)
                values.services += 1
                values.down_time += self.env.now - start_service
                self._add_wait(part, "maintenance", self.env.now - start_service, machine.name)
        if self.production:
            self.production.signal("machine", machine.name)
        pending = self._inspect(part, machine, slot_index)
        if isinstance(machine, Separator) and isinstance(machine.outputs, list):
            pending = (None, part.route_index)
        if pending is None:
            pending = yield from self._resolve_next_gen(part)
        buffer_reserved = False
        destination, _ = pending
        splits = isinstance(machine, Separator) or (
            isinstance(machine.equipment, InjectionMolder) and machine.equipment.cavities > 1)
        if isinstance(destination, Buffer) and not splits:
            spaces = self.buffer_spaces[destination]
            will_block = spaces is not None and spaces.level < 1
            block_start = self.env.now
            if will_block:
                self._set_slot_state(values, slot_index, "BLOCKED")
            buffer_reserved = yield from self._reserve_buffer(part, destination)
            blocked = self.env.now - block_start
            if blocked:
                values.blocked_time += blocked
        self.machine_free_slots[machine].append(slot_index)
        self._set_slot_state(values, slot_index, "STARVED")
        resource.release(request)
        self._notify_resource_freed()
        return pending, buffer_reserved

    def _inspect(self, part, machine, slot=0):
        if self.stations.measure(machine, slot, part):
            self.metrics.machines[machine.name].rejects += 1
            part.scrap_reason = f"Out of tolerance at {machine.name}"
            return None, part.route_index
        rule = self.rules.inspection.get(machine.name)
        if rule and self.rng_quality.random() < rule.defect:
            stats = self.metrics.machines[machine.name]
            detected = self.rng_quality.random() < rule.detection
            self.metrics.log(self.env.now, "defect", part_id=part.part_id,
                             resource=machine.name, detected=detected)
            if detected:
                stats.rejects += 1
                part.scrap_reason = f"Inspection at {machine.name}"
                return None, part.route_index
            stats.escaped += 1
            part.attributes["escaped_defect"] = True
        return None

    def _after_cycle(self, part, machine, slot):
        if self.production:
            self.production.signal("machine", machine.name)
        pending = self._inspect(part, machine, slot)
        if pending is None:
            pending = yield from self._resolve_next_gen(part)
        reserved = False
        if isinstance(pending[0], Buffer):
            reserved = yield from self._reserve_buffer(part, pending[0])
        return pending, reserved

    def _busy_repair(self, machine, slot, part):
        start = self.env.now
        self._set_slot_state(self.metrics.machines[machine.name], slot, "DOWN")
        yield from self._perform_repair_work(machine, machine.failure_profile)
        self._add_wait(part, "breakdown", self.env.now - start, machine.name)
        self.machine_busy_ttf[machine, slot] = self._uptime(machine)

    def _run_processing_with_interrupts(self, machine, slot_index, part, processing_time,
                                        values, workers, schedule):
        """Only the actual cutting interval may be interrupted by a calendar failure."""
        remaining = float(processing_time)
        fp = machine.failure_profile
        key = machine, slot_index
        shifts = [schedule] + [w.shift_schedule or self.plant.shift_schedule for w in workers]
        preemptive = [c for c in shifts if c and c.preempt]
        proc = self.env.active_process
        active = self.machine_active_procs[machine]
        while remaining > 1e-9:
            yield from self._station_open(machine, slot_index, part, preemptive)
            step = remaining
            if fp and fp.mode == "busy_time" and fp.preempt:
                step = min(step, self.machine_busy_ttf[key])
            start = self.env.now
            for c in preemptive:
                step = min(step, c.next_off_shift(start) - start)
            self._set_slot_state(values, slot_index, "PROCESSING")
            active.add(proc)
            try:
                yield from self._work_for(workers, step)
            except simpy.Interrupt as exc:
                if exc.cause != "breakdown":
                    raise
            finally:
                active.discard(proc)
                if fp and not fp.preempt:
                    self._notify_resource_freed()
            elapsed = self.env.now - start
            remaining -= elapsed
            values.processing_time += elapsed
            part.processing_time += elapsed
            if fp and fp.mode == "busy_time":
                self.machine_busy_ttf[key] -= elapsed
                if fp.preempt and self.machine_busy_ttf[key] <= 1e-9 and remaining > 1e-9:
                    yield from self._busy_repair(machine, slot_index, part)

    # ------------------------------------------------------------------
    # ResourcePool dispatching & home-zone parking
    # ------------------------------------------------------------------

    def _simpy_res_for(self, mobile: MobileResource) -> simpy.Resource:
        if isinstance(mobile, Worker):
            return self.worker_resources[mobile]
        return self.transporter_resources[mobile]

    def _active_time_for(self, mobile: MobileResource) -> float:
        if isinstance(mobile, Worker):
            return self.metrics.workers[mobile.name].active_time
        return self.metrics.transporters[mobile.name].active_motion_time

    def _acquire_from_pool(
        self,
        pool: ResourcePool,
        pickup_pos: tuple[float, float],
        part: Part | None, *, staffed=False, skill=None,
    ) -> Generator[Any, Any, tuple[MobileResource, tuple[simpy.Resource, simpy.resources.resource.Request]]]:
        """Dynamically select and acquire an idle resource from ``pool``."""
        while True:
            candidates = pool.resources
            if staffed:
                candidates = [w for w in candidates if w.has_skill(skill)]
                shifts = {w: w.shift_schedule or self.plant.shift_schedule for w in candidates}
                closed = [w for w, c in shifts.items() if c and not c.is_on_shift(self.env.now)]
                candidates = [w for w in candidates if w not in closed]
            idle = [res for res in candidates if not self._simpy_res_for(res).count]
            if staffed and closed and not idle:
                delay = min(shifts[w].next_on_shift(self.env.now) for w in closed) - self.env.now
                yield self._resource_freed | self.env.timeout(delay)
                continue
            if idle:
                rule = pool.dispatch_rule
                if callable(getattr(rule, "select_action", None)):
                    chosen = rule.select_action(
                        self.state_snapshot(),
                        idle,
                        {"pool": pool.name, "pickup": pickup_pos, "part": part},
                    )
                    if chosen not in idle:
                        chosen = idle[0]
                    self.metrics.log_decision(
                        self.env.now,
                        "pool_dispatch",
                        pool=pool.name,
                        chosen=chosen.name,
                        valid=[r.name for r in idle],
                        part_id=part.part_id if part else None,
                    )
                elif rule == "nearest_idle":
                    chosen = min(
                        idle,
                        key=lambda r: self.plant.distance(self.positions[r], pickup_pos),
                    )
                elif rule == "least_utilized":
                    chosen = min(idle, key=self._active_time_for)
                else:  # round_robin
                    idx = self._pool_rr.get(pool, 0)
                    chosen = None
                    n = len(pool.resources)
                    for offset in range(n):
                        cand = pool.resources[(idx + offset) % n]
                        if cand in idle:
                            chosen = cand
                            self._pool_rr[pool] = (idx + offset + 1) % n
                            break
                    if chosen is None:
                        chosen = idle[0]
                self._activity_tokens[chosen] = self._activity_tokens.get(chosen, 0) + 1
                sim_res = self._simpy_res_for(chosen)
                req = sim_res.request()
                yield req
                return chosen, (sim_res, req)
            yield self._resource_freed

    def _schedule_home_return(self, mobile: MobileResource, driver: Worker | None = None) -> None:
        if mobile.home_position is None or mobile.return_to_home_after is None:
            return
        if self.env.now >= self.duration:
            return
        if self.positions[mobile] == mobile.home_position:
            return
        token = self._activity_tokens.get(mobile, 0) + 1
        self._activity_tokens[mobile] = token
        self.env.process(self._home_return_proc(mobile, token, driver))

    def _home_return_proc(
        self, mobile: MobileResource, token: int, driver: Worker | None
    ) -> Generator[Any, Any, None]:
        assert mobile.return_to_home_after is not None and mobile.home_position is not None
        if mobile.return_to_home_after > 0:
            yield self.env.timeout(mobile.return_to_home_after)
        if self._activity_tokens.get(mobile) != token or self.env.now >= self.duration:
            return
        resources = [self._simpy_res_for(mobile)]
        if driver:
            schedule = driver.shift_schedule or self.plant.shift_schedule
            if schedule and not schedule.is_on_shift(self.env.now):
                return
            resources.append(self.worker_resources[driver])
        # Parking is optional. Skip it if another job already has either resource.
        if any(res.count >= res.capacity for res in resources):
            return
        acquired = yield from self._acquire_resources(resources)
        try:
            if self._activity_tokens.get(mobile) != token:
                return
            if isinstance(mobile, Worker):
                yield from self._move_worker_raw(mobile, mobile.home_position, loaded=False)
            else:
                start = self.env.now
                if driver:
                    yield from self._move_worker_raw(driver, self.positions[mobile], loaded=False)
                yield from self._move_transporter(mobile, mobile.home_position, loaded=False, driver=driver)
                self.metrics.transporters[mobile.name].reserved_time += self.env.now - start
                if driver:
                    self._schedule_home_return(driver)
        finally:
            self._release_resources(acquired)

    # ------------------------------------------------------------------
    # Material handling & movement
    # ------------------------------------------------------------------

    def _transport(
        self,
        part: Part,
        origin: PhysicalComponent,
        destination: PhysicalComponent,
    ) -> Generator[Any, Any, None]:
        connection = self.plant.connection(origin, destination)
        if connection is None:
            raise RoutingError(f"No connection exists for {origin.name} -> {destination.name}.")
        if connection.direct:
            if self.record_traces:
                part.record(self.env.now, "transport_end", resource=connection.name,
                            from_location=origin.name, to_location=destination.name,
                            duration=0, distance=0)
            if isinstance(origin, Buffer):
                self._leave_buffer(part, origin)
            return
        if connection.pool is not None:
            yield from self._transport_from_pool(part, origin, destination, connection.pool, connection.worker)
            return
        if connection.transporter is not None:
            vehicle = connection.transporter
            driver = vehicle._driver_for(connection.worker)
            yield from self._dispatch_trip(origin, destination, part, vehicle, driver)
        elif connection.worker is not None:
            yield from self._transport_manual(part, origin, destination, connection.worker)
        else:
            raise RoutingError(f"Connection {connection.name} has no movement resource.")

    def _transport_from_pool(
        self,
        part: Part,
        origin: PhysicalComponent,
        destination: PhysicalComponent,
        pool: ResourcePool,
        fallback_worker: Worker | None,
    ) -> Generator[Any, Any, None]:
        # Collect compatible loads before selecting an idle member. Mixed pools
        # dispatch one job at a time because the eventual capacity is unknown.
        template = pool.resources[0]
        if (isinstance(template, (AGV, Forklift)) and template.capacity > 1
                and all(type(v) is type(template) and v.capacity == template.capacity
                        and v.dwell_time == template.dwell_time for v in pool.resources)):
            yield from self._dispatch_trip(origin, destination, part, template, fallback_worker, pool)
            return
        requested = self.env.now
        chosen, req_pair = yield from self._acquire_from_pool(pool, origin.center, part)
        queue_wait = self.env.now - requested
        if isinstance(chosen, Worker):
            if queue_wait:
                self._add_wait(part, "worker", queue_wait, chosen.name)
            approach_start = self.env.now
            yield from self._move_worker(chosen, origin.center, loaded=False, part=part)
            approach = self.env.now - approach_start
            if approach:
                self._add_wait(part, "worker_approach", approach, chosen.name)
            if isinstance(origin, Buffer):
                self._leave_buffer(part, origin)
            start = self.env.now
            distance = self.plant.distance(origin, destination)
            yield from self._move_worker(chosen, destination.center, loaded=True, part=part)
            travel_time = self.env.now - start
            self._record_material_move(part, origin, destination, distance, travel_time, chosen.name)
            self._release_resources([req_pair])
            self._schedule_home_return(chosen)
        else:
            driver = chosen._driver_for(fallback_worker)
            if driver:
                # Acquire both atomically, so waiting for a driver never holds a vehicle.
                self._release_resources([req_pair])
                req_pair = None
            if queue_wait:
                self._add_wait(part, "pool", queue_wait, chosen.name)
            job = (part, destination, self.env.event(), self.env.now)
            yield from self._trip(origin, chosen, driver, [job], req_pair)

    def _dispatch_trip(self, origin, destination, part, vehicle, driver, pool=None):
        """Collect at pickup, then release parts independently at each stop."""
        done = self.env.event()
        job = (part, destination, done, self.env.now)
        if vehicle.capacity == 1:
            yield from self._trip(origin, vehicle, driver, [job])
            return
        key = (origin, None if vehicle.multi_stop else destination, pool or vehicle, driver)
        batch = self._pending_batches.setdefault(key, [])
        batch.append(job)
        if len(batch) == vehicle.capacity:
            del self._pending_batches[key]
        if len(batch) == 1:
            # One collection window per load. Coalesce simultaneous arrivals even at zero dwell.
            yield self.env.timeout(0)
            if len(batch) < vehicle.capacity and vehicle.dwell_time:
                yield self.env.timeout(vehicle.dwell_time)
            if self._pending_batches.get(key) is batch:
                del self._pending_batches[key]
            reservation = None
            if pool:
                vehicle, reservation = yield from self._acquire_from_pool(pool, origin.center, part)
                driver = vehicle._driver_for(driver)
                if driver:
                    self._release_resources([reservation])
                    reservation = None
            self.env.process(self._trip(origin, vehicle, driver, batch, reservation))
        yield done

    def _acquire_staffed(self, worker, resources):
        """Start a task on shift, taking all required resources together."""
        schedule = (worker.shift_schedule or self.plant.shift_schedule) if worker else None
        while True:
            if schedule and not schedule.is_on_shift(self.env.now):
                yield self.env.timeout(schedule.next_on_shift(self.env.now) - self.env.now)
            acquired = yield from self._acquire_resources(resources)
            if not schedule or schedule.is_on_shift(self.env.now):
                return acquired
            self._release_resources(acquired)

    def _call_worker(self, worker, position):
        self._activity_tokens[worker] = self._activity_tokens.get(worker, 0) + 1
        acquired = yield from self._acquire_staffed(worker, [self.worker_resources[worker]])
        yield from self._move_worker_raw(worker, position, loaded=False)
        return acquired

    def _work_for(self, crew, seconds):
        """Count actual operating intervals, excluding pauses and resource waits."""
        for worker in crew:
            self._labor_started[worker] = self.env.now
        try:
            yield self.env.timeout(seconds)
        finally:
            for worker in crew:
                start = self._labor_started.pop(worker)
                self._labor(worker, self.env.now - start)

    def _labor(self, worker, seconds):
        seconds = min(seconds, max(0, self.env.now - self.warm_up))
        stats = self.metrics.workers[worker.name]
        stats.operating_time += seconds
        stats.active_time += seconds

    def _handle_load(self, vehicle, driver, count, loading):
        helper = vehicle.loading_worker if loading else vehicle.unloading_worker
        if helper:
            acquired = yield from self._call_worker(helper, self.positions[vehicle])
        seconds = count * (vehicle.load_time if loading else vehicle.unload_time)
        rule = self.extensions.get(("handling", vehicle))
        if rule:
            seconds = rule(base=seconds, count=count, loading=int(loading), now=self.env.now)
        if seconds:
            self.metrics.log(self.env.now, "load" if loading else "unload",
                             resource=vehicle.name, duration=seconds,
                             operator=driver.name if driver else None,
                             handler=helper.name if helper else None)
            crew = [w for w in (driver, helper) if w]
            yield from self._work_for(crew, seconds)
            if not isinstance(vehicle, VerticalLift):
                self.metrics.transporters[vehicle.name].handling_time += seconds
        if helper:
            self._release_resources(acquired)
            self._schedule_home_return(helper)

    def _trip(self, origin, vehicle, driver, batch, reservation=None):
        resources = [self.transporter_resources[vehicle]]
        if driver:
            resources.append(self.worker_resources[driver])
        for item in (vehicle, driver):
            if item:
                self._activity_tokens[item] = self._activity_tokens.get(item, 0) + 1
        acquired = [reservation] if reservation else (yield from self._acquire_staffed(driver, resources))
        reserved = self.env.now
        leader = batch[0][0]
        for part, _, _, requested in batch:
            self._add_wait(part, "forklift_resource" if driver else "agv",
                           reserved - requested, vehicle.name)
        if driver:
            yield from self._move_worker(driver, self.positions[vehicle], loaded=False, part=leader)

        def move(end, loaded, part):
            return self._move_transporter(vehicle, end, loaded=loaded, part=part, driver=driver)

        yield from move(origin.center, False, leader)
        stops = {}
        for part, destination, done, _ in batch:
            self._add_wait(part, "forklift_approach" if driver else "agv_approach",
                           self.env.now - reserved, vehicle.name)
            if isinstance(origin, Buffer):
                self._leave_buffer(part, origin)
            stops.setdefault(destination, []).append((part, done))
        stats = self.metrics.transporters[vehicle.name]
        stats.trips += 1
        start = self.env.now
        yield from self._handle_load(vehicle, driver, len(batch), True)
        distance = 0
        legs = []
        for destination, deliveries in stops.items():
            distance += yield from move(destination.center, True, deliveries[0][0])
            if self.record_traces:
                segment = stats.path[-1]
                legs.append((segment["start"], segment["end"], segment["waypoints"]))
            yield from self._handle_load(vehicle, driver, len(deliveries), False)
            for part, done in deliveries:
                self._record_material_move(part, origin, destination, distance,
                                           self.env.now - start, vehicle.name, tuple(legs))
                done.succeed()
        stats.reserved_time += self.env.now - reserved
        self._release_resources(acquired)
        self._schedule_home_return(vehicle, driver)
        if driver:
            self._schedule_home_return(driver)

    def _transport_manual(
        self,
        part: Part,
        origin: PhysicalComponent,
        destination: PhysicalComponent,
        worker: Worker,
    ) -> Generator[Any, Any, None]:
        resource = self.worker_resources[worker]
        requested = self.env.now
        acquired = yield from self._acquire_resources([resource])
        queue_wait = self.env.now - requested
        if queue_wait:
            self._add_wait(part, "worker", queue_wait, worker.name)
        approach_start = self.env.now
        yield from self._move_worker(worker, origin.center, loaded=False, part=part)
        approach = self.env.now - approach_start
        if approach:
            self._add_wait(part, "worker_approach", approach, worker.name)
        if isinstance(origin, Buffer):
            self._leave_buffer(part, origin)
        start = self.env.now
        distance = self.plant.distance(origin, destination)
        yield from self._move_worker(worker, destination.center, loaded=True, part=part)
        travel_time = self.env.now - start
        self._record_material_move(part, origin, destination, distance, travel_time, worker.name)
        self._release_resources(acquired)
        self._schedule_home_return(worker)

    def _move_worker_raw(
        self,
        worker: Worker,
        destination: tuple[float, float],
        *,
        loaded: bool,
    ) -> Generator[Any, Any, None]:
        origin = self.positions[worker]
        waypoints, distance = self.plant.path(origin, destination)
        duration = distance / worker.speed
        if self.record_traces:
            self.metrics.workers[worker.name].path.append(
                {
                    "start": float(self.env.now),
                    "end": float(self.env.now + duration),
                    "from_position": origin,
                    "to_position": destination,
                    "waypoints": waypoints,
                    "loaded": loaded,
                    "part_id": None,
                }
            )
        if duration:
            yield self.env.timeout(duration)
        self.positions[worker] = destination
        stats = self.metrics.workers[worker.name]
        if duration:
            observed = min(duration, max(0, self.env.now - self.warm_up))
            distance *= observed / duration
            duration = observed
        if loaded:
            stats.loaded_distance += distance
        else:
            stats.empty_distance += distance
        stats.travel_time += duration
        stats.active_time += duration

    def _move_worker(
        self,
        worker: Worker,
        destination: tuple[float, float],
        *,
        loaded: bool,
        part: Part,
    ) -> Generator[Any, Any, None]:
        origin = self.positions[worker]
        waypoints, distance = self.plant.path(origin, destination)
        duration = distance / worker.speed
        kind = "loaded" if loaded else "empty"
        if self.record_traces:
            self.metrics.workers[worker.name].path.append(
                {
                    "start": float(self.env.now),
                    "end": float(self.env.now + duration),
                    "from_position": origin,
                    "to_position": destination,
                    "waypoints": waypoints,
                    "loaded": loaded,
                    "part_id": part.part_id,
                }
            )
        self.metrics.log(
            self.env.now,
            f"worker_{kind}_move_start",
            part_id=part.part_id,
            product=part.product.name,
            resource=worker.name,
            from_position=origin,
            to_position=destination,
            duration=duration,
            distance=distance,
        )
        if duration:
            yield self.env.timeout(duration)
        self.positions[worker] = destination
        stats = self.metrics.workers[worker.name]
        if duration:
            observed = min(duration, max(0, self.env.now - self.warm_up))
            distance *= observed / duration
            duration = observed
        if loaded:
            stats.loaded_distance += distance
        else:
            stats.empty_distance += distance
        stats.travel_time += duration
        stats.active_time += duration

    def _move_transporter(
        self,
        transporter: AGV | Forklift,
        destination: tuple[float, float],
        *,
        loaded: bool,
        part: Part | None = None,
        driver: Worker | None = None,
        detour: bool = False,
    ) -> Generator[Any, Any, float]:
        if transporter.operating_mode == "manual" and driver is None:
            raise SimulationError(f"{transporter.name} cannot move without a driver.")
        origin = self.positions[transporter]
        waypoints, distance = transporter.path(self.plant, origin, destination, self.fleet.blocked)
        if not detour:
            yield from self.fleet.prepare(self, transporter, destination, distance, driver)
        yield from self.fleet.enter(transporter, waypoints, distance)
        duration = transporter.travel_seconds(distance, loaded)
        if not 0 <= duration < float("inf"):
            raise SimulationError(f"Invalid travel duration for {transporter.name}.")
        stats = self.metrics.transporters[transporter.name]
        if self.record_traces:
            stats.path.append(
                {
                    "start": float(self.env.now),
                    "end": float(self.env.now + duration),
                    "from_position": origin,
                    "to_position": destination,
                    "waypoints": waypoints,
                    "loaded": loaded,
                    "part_id": part.part_id if part else None,
                }
            )
        self.metrics.log(
            self.env.now,
            "transporter_loaded_move_start" if loaded else "transporter_empty_move_start",
            part_id=part.part_id if part else None,
            product=part.product.name if part else None,
            driver=driver.name if driver else None,
            resource=transporter.name,
            from_position=origin,
            to_position=destination,
            duration=duration,
            distance=distance,
        )
        if duration:
            yield self.env.timeout(duration)
        self.fleet.leave(transporter)
        self.positions[transporter] = destination
        if loaded:
            stats.loaded_distance += distance
        else:
            stats.empty_distance += distance
        stats.travel_time += duration
        stats.active_motion_time += duration
        if driver:
            self.positions[driver] = destination
            labor = self.metrics.workers[driver.name]
            observed = min(duration, max(0, self.env.now - self.warm_up))
            observed_distance = distance * observed / duration if duration else 0
            if loaded:
                labor.loaded_distance += observed_distance
            else:
                labor.empty_distance += observed_distance
            labor.travel_time += observed
            labor.active_time += observed
            if self.record_traces:
                labor.path.append(dict(stats.path[-1], combined_with=transporter.name))
        return distance

    def _record_material_move(
        self,
        part: Part,
        origin: PhysicalComponent,
        destination: PhysicalComponent,
        distance: float,
        duration: float,
        resource: str,
        legs: tuple = (),
    ) -> None:
        part.travel_distance += distance
        part.transport_time += duration
        if self.record_traces:
            part.record(
                self.env.now,
                "transport_end",
                resource=resource,
                legs=legs,
                from_location=origin.name,
                to_location=destination.name,
                duration=duration,
                distance=distance,
            )
        self.metrics.log(
            self.env.now,
            "transport_end",
            part_id=part.part_id,
            product=part.product.name,
            resource=resource,
            from_location=origin.name,
            to_location=destination.name,
            duration=duration,
            distance=distance,
        )
        key = (origin.name, destination.name, part.product.name)
        flow = self.metrics.flow.setdefault(
            key,
            {"trips": 0.0, "distance_per_trip": distance, "total_distance": 0.0},
        )
        flow["trips"] += 1
        flow["total_distance"] += distance

    def _add_wait(self, part: Part, category: str, duration: float, resource: str) -> None:
        duration = float(duration)
        if duration <= 0:
            return
        part.waiting_time += duration
        part.waiting_by_category[category] = part.waiting_by_category.get(category, 0.0) + duration
        if self.record_traces:
            part.record(
                self.env.now,
                "wait_end",
                resource=resource,
                category=category,
                duration=duration,
            )
        self.metrics.log(
            self.env.now,
            "wait_end",
            part_id=part.part_id,
            product=part.product.name,
            resource=resource,
            category=category,
            duration=duration,
        )

    def _complete(self, part: Part, sink: Sink) -> None:
        part.completion_time = float(self.env.now)
        if self.record_traces:
            part.record(self.env.now, "completed", resource=sink.name)
        self.completed.append(part)
        if self.production and "_unit" in part.attributes:
            name = part.attributes["order"]
            self.production.shipped[name] += 1
            if self.production.shipped[name] == self.production.orders[name].quantity:
                self.production.signal("fulfilled", name)
        self.metrics.wip.update(
            self.env.now, max(0, self.metrics.wip.value - 1), record_timeline=self.record_traces
        )
        if self.conwip_tokens is not None and self.conwip_tokens.level < self.conwip_tokens.capacity:
            self.conwip_tokens.put(1)
        self._return_cards(part)
        if self.record_traces:
            self.metrics.completed_timeline.append((self.env.now, len(self.completed)))
        self.metrics.log(
            self.env.now,
            "completed",
            part_id=part.part_id,
            product=part.product.name,
            resource=sink.name,
        )

    def _scrap(self, part: Part) -> None:
        if self.production:
            self.production.reject(part.attributes.get("_unit"))
        self._return_cards(part)
        part.scrapped_time = float(self.env.now)
        if self.record_traces:
            part.record(self.env.now, "scrapped", reason=part.scrap_reason or "routing decision")
        self.scrapped.append(part)
        self.metrics.wip.update(
            self.env.now, max(0, self.metrics.wip.value - 1), record_timeline=self.record_traces
        )
        if self.conwip_tokens is not None and self.conwip_tokens.level < self.conwip_tokens.capacity:
            self.conwip_tokens.put(1)
        if self.record_traces:
            self.metrics.scrap_timeline.append((self.env.now, len(self.scrapped)))
        self.metrics.log(
            self.env.now,
            "scrapped",
            part_id=part.part_id,
            product=part.product.name,
            reason=part.scrap_reason or "routing decision",
        )
