"""One motion clock per conveyor, shared by all loads in transit."""
from collections import deque
from math import inf

from .exceptions import SimulationError


class BeltClock:
    def __init__(self, engine, belt):
        self.engine, self.belt, self.env = engine, belt, engine.env
        self.profile = belt.failure_profile
        self.calendar = self.profile and self.profile.mode == "calendar_time"
        self.remaining = self._uptime()
        self.queue = deque()
        self.changed = self.env.event()
        self.moving_since = None
        self.travel = 0.0
        self.ready = self.env.event().succeed()
        self.env.process(self.run())

    def _uptime(self):
        if not self.profile:
            return inf
        value = float(self.profile.mtbf.sample(self.engine.rng_failures))
        if not 0 < value < inf:
            raise SimulationError(f"{self.belt.name} requires positive finite time between failures.")
        return value

    def enter(self):
        elapsed = 0 if self.moving_since is None else self.env.now - self.moving_since
        arrived, released = self.env.event(), self.env.event()
        self.queue.append((self.travel + elapsed + self.belt.transit_time, arrived, released))
        if not self.changed.triggered:
            self.changed.succeed()
        return arrived, released

    def run(self):
        while True:
            if not self.queue and self.remaining <= 0 and not self.calendar:
                # At an exact cycle boundary, defer repair until the next demand.
                self.changed = self.env.event()
                yield self.changed
            # Loads already at the discharge point finish together at a failure boundary.
            at_exit = self.queue and self.queue[0][0] <= self.travel
            if self.remaining <= 0 and not at_exit:
                if self.ready.triggered:
                    self.ready = self.env.event()
                start = self.env.now
                yield from self.engine._perform_repair_work(self.belt, self.profile)
                self.engine.metrics.log(start, "belt_repair", resource=self.belt.name,
                                        duration=self.env.now - start)
                self.remaining = self._uptime()
                self.ready.succeed()
            if not self.queue:
                self.changed = self.env.event()
                start = self.env.now
                if self.calendar and start + self.remaining < self.engine.duration:
                    yield self.changed | self.env.timeout(self.remaining)
                    self.remaining -= self.env.now - start
                else:
                    yield self.changed
                    if self.calendar:
                        self.remaining -= self.env.now - start
                continue
            target, arrived, released = self.queue[0]
            delay = max(0, target - self.travel)
            if delay and self.profile and self.profile.preempt and self.remaining < delay:
                delay = self.remaining
            self.moving_since = self.env.now
            yield self.env.timeout(delay)
            self.travel += delay
            self.remaining -= delay
            self.moving_since = None
            if self.travel + 1e-10 < target:
                continue
            self.queue.popleft()
            arrived.succeed()
            if not self.belt.accumulating:
                # An occupied discharge point stops every following load.
                self.ready = self.env.event()
                start = self.env.now
                yield released
                if self.calendar:
                    self.remaining -= self.env.now - start
                self.ready.succeed()
