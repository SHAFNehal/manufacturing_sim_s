"""Run-local cycle execution for configurable production equipment."""
from collections import defaultdict
from math import isfinite

import simpy

from .equipment import (
    CNC, Furnace, Gauge, InjectionMolder, Lathe, ManualStation, Mill, Packer,
    Palletizer, Press, Printer3D, RobotCell, Welder,
)
from .exceptions import SimulationError


class Stations:
    """Shared tooling, robot reservations, labor history and cycle evidence."""

    def __init__(self, engine):
        self.engine = engine
        self.resources = {w.name: w for w in [*engine.plant.components, *engine.plant.pools]}
        self.locks = defaultdict(lambda: simpy.Resource(engine.env))
        self.active_tool = {}
        self.uses = defaultdict(int)
        self.experience = defaultdict(int)
        self.fatigue = defaultdict(float)
        self.events = []

    def measure(self, machine, slot, part):
        p = machine.equipment
        if not isinstance(p, Gauge):
            return False
        completed = self.engine.completed_cycles[machine, slot] - 1
        age = completed % p.calibrate_every if p.calibrate_every else completed
        actual = part.attributes.get(p.dimension, p.nominal)
        if type(actual) not in (float, int) or not isfinite(actual):
            raise SimulationError(f"Invalid measurement {p.dimension} at {machine.name}.")
        measured = actual + p.bias + age * p.drift + self.engine.rng_quality.normal(0, p.deviation)
        failed = not p.nominal - p.tolerance <= measured <= p.nominal + p.tolerance
        part.attributes["measurement"] = float(measured)
        now = self.engine.env.now
        self.events.append(dict(machine=machine.name, slot=slot, part=part.part_id, start=now, end=now,
                                phase="measure", seconds=0, measurement=measured, rejected=failed))
        return failed


class StationCycle:
    def __init__(self, engine, machine, slot, part, members):
        self.engine, self.env, self.state = engine, engine.env, engine.stations
        self.machine, self.slot, self.part, self.members = machine, slot, part, members
        self.key = machine, slot
        self.values = engine.metrics.machines[machine.name]
        self.c, self.p = machine.cycle, machine.equipment
        self.number = engine.completed_cycles.get(self.key, 0) + 1
        self.schedule = machine.shift_schedule or engine.plant.shift_schedule
        self.locks = []

    def record(self, phase, start, **extra):
        self.state.events.append(dict(machine=self.machine.name, slot=self.slot, part=self.part.part_id,
                                      phase=phase, start=start, end=self.env.now,
                                      seconds=self.env.now-start, **extra))

    def status(self, name):
        self.engine._set_slot_state(self.values, self.slot, name)

    def task(self, phase, seconds, assignment=None, state="SETUP"):
        if not seconds:
            return
        e = self.engine
        start = self.env.now
        yield from e._station_open(self.machine, self.slot, self.part, [self.schedule])
        if assignment:
            self.status("WAITING_FOR_WORKER")
        crew, claims = yield from e._staff_station(assignment, self.machine, self.part, schedule=self.schedule)
        yield from e._station_open(self.machine, self.slot, self.part, [self.schedule] +
                                   [w.shift_schedule or e.plant.shift_schedule for w in crew])
        if self.env.now > start:
            self.record("wait for " + phase, start)
        self.status(state)
        start = self.env.now
        yield from e._work_for(crew, seconds)
        self.record(phase, start, workers=", ".join(w.name for w in crew))
        e._add_wait(self.part, phase, seconds, self.machine.name)
        e._finish_staff(crew, claims)

    def material(self):
        if not self.c.consumable:
            return
        e = self.engine
        account = e.production.accounts[self.c.consumable]
        count = self.c.units_per_cycle
        if isinstance(self.p, Printer3D):
            count *= self.p.material_per_part * len(self.members)
        start = self.env.now
        self.status("STARVED")
        tickets = [account.reserve(self.part.attributes.get("order", "")) for _ in range(count)]
        while True:
            yield self.env.all_of(tickets)
            stale = [i for i, t in enumerate(tickets) if t not in t.value.claims
                     or 0 < t.value.expires <= self.env.now]
            if not stale:
                break
            for i in stale:
                tickets[i] = account.reserve(tickets[i].order)
        for ticket in tickets:
            account.issue(ticket, ticket.order, "consumed")
        for _ in tickets:
            yield from account.pick(self.part)
        self.record("supply", start, sku=self.c.consumable, quantity=count,
                    lots=", ".join(t.value.name for t in tickets))
        e._add_wait(self.part, "supply", self.env.now-start, self.machine.name)

    def prepare(self, previous):
        p, c = self.p, self.c
        yield from self.material()
        shared = []
        if c.fixture:
            shared.append(("fixture", c.fixture))
        if isinstance(p, RobotCell) and p.robot:
            shared.append(("robot", p.robot))
        if shared:
            start = self.env.now
            self.status("BLOCKED")
            self.locks = yield from self.engine._acquire_resources([self.state.locks[k] for k in shared])
            if start < self.env.now:
                self.record("shared resource wait", start)
                self.engine._add_wait(self.part, "fixture", self.env.now-start, self.machine.name)
        if isinstance(p, Press) and previous is not None and previous != self.part.product.name:
            yield from self.task("die change", p.die_change, self.machine.setup_worker)
        if isinstance(p, Gauge) and p.calibrate_every and self.number > 1 and (self.number-1) % p.calibrate_every == 0:
            yield from self.task("calibration", p.calibration_time,
                                 self.state.resources.get(c.technician, self.machine.setup_worker), "DOWN")
            self.values.services += 1
        yield from self.task("load", c.load_time, self.state.resources.get(c.loader, self.machine.worker))

    def steps(self, base, crew):
        p, state = self.p, self.state
        if isinstance(p, ManualStation):
            factors = []
            for w in crew:
                key = (w, self.machine)
                fatigue = state.fatigue[w]
                if p.rest_after and any(state.fatigue[member] >= p.rest_after for member in crew):
                    fatigue = 0
                practice = max(p.minimum_factor, (1 + state.experience[key]) ** -p.learning)
                factors.append(practice * (1 + p.fatigue_per_hour * fatigue / 3600))
            base *= max(factors) * p.ergonomic_factor
        if not self.c.machine_paced and (not p or isinstance(p, ManualStation)):
            base /= max(1, len(crew))
        stages = [("process", base)]
        if isinstance(p, CNC):
            for tool, duration in p.operations():
                if state.active_tool.get(self.key) != tool:
                    stages.append(("change " + tool, p.tool_change))
                    state.active_tool[self.key] = tool
                key = self.key, tool
                if p.tool_life and state.uses[key] >= p.tool_life:
                    stages.append(("replace " + tool, p.replacement_time))
                    state.uses[key] = 0
                state.uses[key] += 1
                stages.append(("cut " + tool, duration))
            if isinstance(p, Lathe):
                stages.append(("turn", 60 * p.revolutions / p.rpm))
            if isinstance(p, Mill):
                stages.append(("mill", 60 * p.path_length / p.feed))
        elif isinstance(p, Press):
            stages.append(("stroke", 60 * p.strokes / p.strokes_per_minute))
        elif isinstance(p, InjectionMolder):
            stages.append(("cool", p.cooling_time))
        elif isinstance(p, Furnace):
            stages = [("heat", p.heating_time), ("soak", base), ("cool", p.cooling_time)]
        elif isinstance(p, RobotCell):
            stages = [("pick", p.pick_time), ("move", base), ("place", p.place_time)]
        elif isinstance(p, Welder):
            stages.append(("weld", 60 * p.seam_length / p.weld_speed))
        elif isinstance(p, Palletizer):
            stages.append(("stack", p.layer_time * p.layers))
        elif isinstance(p, Printer3D):
            stages.append(("print", 60 * len(self.members) * p.material_per_part / p.deposition_rate))
        return [(name, duration) for name, duration in stages if duration]

    def run(self, stages, crew):
        if isinstance(self.p, ManualStation) and self.p.rest_after:
            if any(self.state.fatigue[w] >= self.p.rest_after for w in crew):
                self.status("OFF_SHIFT")
                start = self.env.now
                yield self.env.timeout(self.p.rest_time)
                self.record("rest", start)
                self.engine._add_wait(self.part, "rest", self.p.rest_time, self.machine.name)
                for w in crew:
                    self.state.fatigue[w] = 0
                yield from self.engine._station_open(self.machine, self.slot, self.part, [self.schedule] +
                    [w.shift_schedule or self.engine.plant.shift_schedule for w in crew])
        for phase, seconds in stages:
            start = self.env.now
            yield from self.engine._run_processing_with_interrupts(
                self.machine, self.slot, self.part, seconds, self.values, crew, self.schedule)
            if self.p or self.c != self.engine.default_cycle:
                self.record(phase, start, productive=seconds, units=len(self.members),
                            workers=", ".join(w.name for w in crew))
            if isinstance(self.p, ManualStation):
                for worker in crew:
                    self.state.experience[worker, self.machine] += 1
                    self.state.fatigue[worker] += seconds

    def finish(self):
        p, c = self.p, self.c
        yield from self.task("unload", c.unload_time, self.state.resources.get(c.unloader, self.machine.worker))
        if self.number % c.clean_every == 0:
            yield from self.task("clean", c.clean_time, self.state.resources.get(c.cleaner, self.machine.worker))
        if self.locks:
            self.engine._release_resources(self.locks)
        if isinstance(p, (Packer, Palletizer, Printer3D)):
            group = f"{self.machine.name}-{self.slot}-{self.number}"
            for i, member in enumerate(self.members):
                member.attributes["container"] = group
                if isinstance(p, Palletizer):
                    layer, cell = divmod(i, p.rows * p.columns)
                    member.attributes["pallet_position"] = [layer+1, cell//p.columns+1, cell%p.columns+1]
