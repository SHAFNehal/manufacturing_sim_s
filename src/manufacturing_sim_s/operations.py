"""Optional production rules and default fleet constraints. Times in seconds, lengths in feet."""
from __future__ import annotations

from dataclasses import dataclass, field

import simpy

from .components import Machine, Source
from .exceptions import PlantConfigurationError, SimulationError


@dataclass(frozen=True)
class Order:
    name: str
    product: str
    quantity: int
    due: float
    release: float = 0
    priority: int = 0


@dataclass(frozen=True)
class Stock:
    initial: int = 20
    reorder_point: int = 5
    safety_stock: int = 2
    lot: int = 20
    lead_time: float = 60


@dataclass(frozen=True)
class Batch:
    minimum: int = 2
    maximum: int = 4


@dataclass(frozen=True)
class Maintenance:
    interval: float = 3600
    duration: float = 120


@dataclass(frozen=True)
class Inspection:
    defect: float = 0.02
    detection: float = 0.95


@dataclass
class Operations:
    orders: list[Order] = field(default_factory=list)
    stock: dict[str, Stock] = field(default_factory=dict)
    batches: dict[str, Batch] = field(default_factory=dict)
    maintenance: dict[str, Maintenance] = field(default_factory=dict)
    inspection: dict[str, Inspection] = field(default_factory=dict)
    traffic: bool = True
    battery: bool = True
    range_ft: float = 50000
    reserve: float = 0.1
    charge_seconds: float = 900
    chargers: int = 1
    station: tuple[float, float] | None = None

    @classmethod
    def from_dict(cls, data):
        data = dict(data)
        data["orders"] = [Order(**o) for o in data.get("orders", [])]
        for key, kind in (("stock", Stock), ("batches", Batch),
                          ("maintenance", Maintenance), ("inspection", Inspection)):
            data[key] = {k: kind(**v) for k, v in data.get(key, {}).items()}
        if data.get("station") is not None:
            data["station"] = tuple(data["station"])
        return cls(**data)

    def validate(self, plant):
        def check(valid, message):
            if not valid:
                raise PlantConfigurationError(message)

        sources = {c.name for c in plant.components if isinstance(c, Source)}
        machines = {c.name for c in plant.components if type(c) is Machine}
        products = {p.name for p in plant.products if p.route and isinstance(p.route[0], Source)}
        check(set(self.stock) <= sources, "Stock must reference a source.")
        check(set(self.batches) | set(self.maintenance) | set(self.inspection) <= machines,
              "Batch, maintenance and inspection rules require ordinary machines.")
        check(len({o.name for o in self.orders}) == len(self.orders), "Duplicate order name.")
        for o in self.orders:
            check(o.name and o.product in products and isinstance(o.quantity, int)
                  and o.quantity > 0 and 0 <= o.release <= o.due < float("inf"),
                  f"Invalid product, release, due date or quantity for {o.name}.")
        for rule in self.stock.values():
            check(all(isinstance(n, int) and n >= 0 for n in
                      (rule.initial, rule.reorder_point, rule.safety_stock, rule.lot))
                  and rule.lot > 0 and 0 <= rule.lead_time < float("inf"), "Invalid stock policy.")
        for b in self.batches.values():
            check(isinstance(b.minimum, int) and isinstance(b.maximum, int)
                  and 1 <= b.minimum <= b.maximum, "Invalid batch sizes.")
        for m in self.maintenance.values():
            check(0 < m.interval < float("inf") and 0 < m.duration < float("inf"),
                  "Invalid maintenance timing.")
        for q in self.inspection.values():
            check(0 <= q.defect <= 1 and 0 <= q.detection <= 1, "Invalid inspection probabilities.")
        if self.station is not None:
            check(len(self.station) == 2 and 0 <= self.station[0] <= plant.width
                  and 0 <= self.station[1] <= plant.height, "Charging station outside plant.")
        check(isinstance(self.chargers, int) and self.chargers >= 1 and 0 <= self.reserve < 1
              and 0 < self.range_ft < float("inf") and 0 < self.charge_seconds < float("inf"),
              "Invalid battery settings.")


def _crosses(a, b, c, d):
    """Closed segment intersection, including shared endpoints and collinear overlaps."""
    def side(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])

    for i in (0, 1):
        if max(min(a[i], b[i]), min(c[i], d[i])) > min(max(a[i], b[i]), max(c[i], d[i])):
            return False
    return side(a,b,c)*side(a,b,d) <= 0 and side(c,d,a)*side(c,d,b) <= 0


class Fleet:
    """Reserve whole paths atomically so a vehicle never holds one crossing while awaiting another."""

    def __init__(self, env, rules, metrics):
        self.env, self.rules, self.metrics = env, rules, metrics
        self.chargers = simpy.Resource(env, capacity=rules.chargers)
        self.active = {}
        self.changed = env.event()

    def prepare(self, engine, vehicle, destination, distance, driver=None):
        """Top up at pickup or make an empty round trip to a fixed charging station."""
        r = self.rules
        if not vehicle.battery_powered or not r.battery or not distance:
            return
        stats = self.metrics.transporters[vehicle.name]
        origin = engine.positions[vehicle]
        station = r.station or origin
        back = engine.plant.distance(destination, station) if r.station else 0
        need = (distance + back) / r.range_ft
        if need > 1 + 1e-10:
            raise SimulationError(f"{vehicle.name} leg and return exceed full battery range.")
        if stats.charge + 1e-10 < min(1, need + r.reserve):
            out = engine.plant.distance(origin, station) / r.range_ft
            inbound = engine.plant.distance(station, origin) / r.range_ft
            if out > stats.charge + 1e-10 or inbound + need > 1 + 1e-10:
                raise SimulationError(f"{vehicle.name} cannot reach charger and complete leg.")
            if out:
                yield from engine._move_transporter(vehicle, station, loaded=False, driver=driver, detour=True)
            start = self.env.now
            with self.chargers.request() as request:
                yield request
                stats.charge_wait += self.env.now - start
                duration = (1 - stats.charge) * r.charge_seconds
                self.metrics.log(self.env.now, "charge", resource=vehicle.name, duration=duration,
                                 position=station)
                yield self.env.timeout(duration)
                stats.charges += 1
                stats.charging_time += duration
                stats.charge = 1
            if inbound:
                yield from engine._move_transporter(vehicle, origin, loaded=False, driver=driver, detour=True)

    def blocked(self, path):
        return any(_crosses(a, b, c, d) for held in self.active.values()
                   for c, d in held for a, b in zip(path, path[1:]))

    def enter(self, vehicle, path, distance):
        r = self.rules
        stats = self.metrics.transporters[vehicle.name]
        if vehicle.battery_powered and r.battery:
            stats.charge = max(0, stats.charge - distance / r.range_ft)
        if r.traffic and vehicle.floor_traffic and distance:
            start = self.env.now
            segments = list(zip(path, path[1:]))
            while self.blocked(path):
                yield self.changed
            self.active[vehicle] = segments
            if self.env.now > start:
                stats.traffic_wait += self.env.now - start
                self.metrics.log(self.env.now, "traffic_wait", resource=vehicle.name,
                                 duration=self.env.now - start)

    def leave(self, vehicle):
        if vehicle in self.active:
            del self.active[vehicle]
            self.changed.succeed()
            self.changed = self.env.event()
