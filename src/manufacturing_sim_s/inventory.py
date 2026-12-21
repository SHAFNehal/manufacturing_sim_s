"""Run-local stock, lot reservations, physical stores and supplier deliveries."""
from collections import deque
from dataclasses import dataclass, field
from math import ceil, inf

from .components import Part
from .handling import ASRS
from .exceptions import SimulationError


@dataclass(eq=False)
class Lot:
    name: str
    quantity: int
    expires: float = 0
    held: int = 0
    claims: set = field(default_factory=set)

    @property
    def free(self):
        return self.quantity - self.held - len(self.claims)


class Account:
    def __init__(self, production, item):
        self.production = production
        self.engine, self.env = production.engine, production.env
        self.item = item
        self.store = production.components.get(item.storage)
        self.lots = []
        self.pending = deque()
        self.on_hand = self.reserved = self.held = self.on_order = self.sequence = 0
        if item.initial:
            self.add(item.initial, "opening", item.expires)
        self.log("opening", item.initial, lot="opening")

    @property
    def available(self):
        return self.on_hand - self.reserved - self.held

    def log(self, action, quantity, order="", lot=""):
        self.engine.metrics.inventory.append(dict(
            time=self.env.now, sku=self.item.sku, location=self.item.location,
            action=action, quantity=quantity, order=order, lot=lot, quarantined=self.held,
            on_hand=self.on_hand, reserved=self.reserved, available=self.available,
            on_order=self.on_order, waiting=len(self.pending), value=self.on_hand * self.item.unit_cost))

    def space(self, delta, reserved=False):
        if not self.store or not delta:
            return
        slots = self.engine.buffer_spaces[self.store]
        if slots is not None and not reserved:
            if delta > slots.level:
                raise SimulationError(f"Insufficient space at {self.store.name} for {delta} units.")
            if delta > 0:
                slots.get(delta)
            else:
                slots.put(-delta)
        occupancy = self.engine.metrics.buffers[self.store.name].occupancy
        occupancy.update(self.env.now, occupancy.value + delta, record_timeline=self.engine.record_traces)

    def add(self, quantity, lot, expires=0, held=False, reserved=False):
        self.space(quantity, reserved)
        self.on_hand += quantity
        if held:
            self.held += quantity
        batch = Lot(lot, quantity, expires, quantity if held else 0)
        self.lots.append(batch)
        if expires and expires < self.production.end:
            self.env.process(self.expire(batch))

    def expire(self, lot):
        yield self.env.timeout(max(0, lot.expires - self.env.now))
        if not lot.quantity:
            return
        before = self.available
        self.reserved -= len(lot.claims)
        for ticket in lot.claims:
            if hasattr(ticket, "expired"):
                ticket.expired.succeed()
        lot.claims.clear()
        self.on_hand -= lot.quantity
        self.held -= lot.held
        self.space(-lot.quantity)
        self.log("expired", lot.quantity, lot=lot.name)
        lot.quantity = lot.held = 0
        if self is self.production.accounts[self.item.sku]:
            self.production.signal("inventory", self.item.sku, before, self.available)
        self.allocate()

    def candidates(self, name=""):
        lots = [b for b in self.lots if b.quantity and (not name or b.name == name)
                and (not b.expires or b.expires > self.env.now)]
        if self.item.rotation == "fefo":
            lots.sort(key=lambda b: b.expires or inf)
        return lots

    def reserve(self, order="", unit=""):
        ready = self.env.event()
        ready.order, ready.unit = order, unit
        self.pending.append(ready)
        if not self.available:
            self.log("shortage", 1, order)
        self.allocate()
        return ready

    def claim(self, ready, lot):
        lot.claims.add(ready)
        self.reserved += 1
        self.log("reserved", 1, ready.order, lot.name)
        ready.succeed(lot)
        if self is self.production.accounts[self.item.sku]:
            self.production.signal("inventory", self.item.sku, self.available + 1, self.available)

    def release(self, ready):
        if not ready.triggered:
            self.pending.remove(ready)
            ready.succeed(None)
        elif ready.value and ready in ready.value.claims:
            ready.value.claims.remove(ready)
            self.reserved -= 1
        else:
            return
        self.log("released", 1, ready.order, ready.value.name if ready.value else "")

    def allocate(self):
        while self.pending and self.available:
            lot = next((b for b in self.candidates() if b.free), None)
            if lot is None:
                break
            self.claim(self.pending.popleft(), lot)
        item = self.item
        if not item.lot_size or self.env.now >= self.production.end:
            return
        target = item.reorder_point + item.safety_stock
        while self.available + self.on_order - len(self.pending) <= target:
            self.sequence += 1
            delay = item.lead_time
            rng = self.production.supply_rng
            if item.lead_time_max:
                delay = rng.uniform(delay, item.lead_time_max)
            due = self.env.now + delay
            quantity = item.lot_size
            vendor = self.production.suppliers.get(item.supplier)
            if vendor:
                if rng.random() >= vendor.reliability:
                    delay += vendor.delay
                quantity = ceil(quantity * vendor.fill_rate)
            self.schedule(self.env.now + delay, quantity, f"PO-{self.sequence}", item.lot_size,
                          item.supplier, due, self.env.now + delay + item.shelf_life if item.shelf_life else 0)

    def schedule(self, time, quantity, lot, ordered, supplier, due, expires):
        if ordered:
            self.on_order += ordered
            self.log("ordered", ordered, lot=lot)
        delivery = dict(sku=self.item.sku, location=self.item.location, supplier=supplier,
                        lot=lot, ordered=ordered or quantity, due=due, expected=time,
                        received=0, actual=None, status="pending")
        self.production.deliveries.append(delivery)
        if time < self.production.end:
            self.env.process(self.receive(time, quantity, lot, ordered, expires, delivery))

    def receive(self, time, quantity, lot, ordered, expires, delivery):
        if time > self.env.now:
            yield self.env.timeout(time - self.env.now)
        slots = self.engine.buffer_spaces.get(self.store)
        if slots is not None:
            if quantity > slots.capacity:
                raise SimulationError(f"Delivery exceeds {self.store.name} capacity. Split the receipt.")
            request = slots.get(quantity)
            if not request.triggered:
                delivery["status"] = "waiting for space"
                self.log("dock_wait", quantity, lot=lot)
                yield request | self.production.cutoff
                if not request.triggered:
                    request.cancel()
                    return
                if self.env.now >= self.production.end:
                    slots.put(quantity)
                    return
        self.on_order -= ordered
        self.add(quantity, lot, expires, reserved=slots is not None)
        self.log("received", quantity, lot=lot)
        delivery.update(received=quantity, actual=time, putaway=self.env.now,
                        status="short" if quantity < ordered else "late" if time > delivery["due"] else "on time")
        self.allocate()

    def issue(self, ready, order="", action="issued"):
        lot = ready.value
        lot.claims.remove(ready)
        lot.quantity -= 1
        self.on_hand -= 1
        self.reserved -= 1
        self.log(action, 1, order, lot.name)

    def pick(self, part, transfer=False):
        if not self.store:
            return
        if isinstance(self.store, ASRS):
            yield from self.engine._shuttle(part, self.store, "retrieve")
        if self.item.picker:
            worker = self.production.components[self.item.picker]
            start = self.env.now
            req = yield from self.engine._call_worker(worker, self.store.center)
            self.engine._add_wait(part, "picking", self.env.now - start, worker.name)
            self.engine.metrics.log(self.env.now, "pick", resource=worker.name,
                                    part_id=part.part_id, duration=self.item.pick_time)
            yield from self.engine._work_for([worker], self.item.pick_time)
            part.transport_time += self.item.pick_time
            self.engine._release_resources(req)
            self.engine._schedule_home_return(worker)
        if not transfer:
            self.space(-1)

    def adjust(self, row):
        lots = self.candidates(row.lot)
        action, qty = row.action, row.quantity
        if action == "count":
            difference = qty - sum(b.quantity for b in lots)
            if difference >= 0:
                if difference:
                    self.add(difference, row.lot or "count")
                self.log("gain", difference, lot=row.lot)
                self.allocate()
                return
            action, qty = "loss", -difference
        eligible = lambda b: b.held if action in ("clear", "discard") else b.free
        total = sum(map(eligible, lots))
        if qty > total:
            raise SimulationError(f"{action} exceeds eligible stock of {row.sku} at {self.item.location}.")
        remaining = qty or total
        before = self.available
        for lot in lots:
            n = min(remaining, eligible(lot))
            if not n:
                continue
            if action in ("loss", "discard"):
                self.space(-n)
                lot.quantity -= n
                self.on_hand -= n
            if action != "loss":
                change = n if action == "quarantine" else -n
                lot.held += change
                self.held += change
            self.log(action, n, lot=lot.name)
            remaining -= n
        if self is self.production.accounts[row.sku]:
            self.production.signal("inventory", row.sku, before, self.available)
        self.allocate()


def transfer(production, row):
    """Reserve destination space before retrieving and moving each physical unit."""
    source = production.bins[row.sku, row.source]
    target = production.bins[row.sku, row.destination]
    remaining = row.quantity
    if row.time >= production.end:
        return
    if row.time:
        yield production.env.timeout(row.time)
    lots = source.candidates(row.lot)
    if sum(b.free for b in lots) < row.quantity:
        raise SimulationError(f"Not enough unreserved {row.sku} for transfer from {row.source}.")
    for lot in lots:
        for _ in range(min(remaining, lot.free)):
            ticket = production.env.event()
            ticket.order = ""
            source.claim(ticket, lot)
            product = production.products.get(row.sku)
            if product is None:
                from .components import Product
                product = Product(row.sku, [source.store, target.store])
            part = Part(product, production.env.now, source.store)
            production.env.process(move_unit(source, target, ticket, part))
            remaining -= 1
            if not remaining:
                source.allocate()
                return


def move_unit(source, target, ticket, part):
    engine = source.engine
    lot = ticket.value
    move = dict(sku=source.item.sku, lot=lot.name, source=source.item.location,
                destination=target.item.location, requested=source.env.now,
                departure=None, arrival=None, status="waiting for space")
    source.production.moves.append(move)
    slots = engine.buffer_spaces[target.store]
    reserved = slots is not None
    if reserved:
        request = slots.get(1)
        ticket.expired = source.env.event()
        yield request | source.production.cutoff | ticket.expired
        if ticket not in lot.claims:
            move["status"] = "expired"
        if not request.triggered:
            request.cancel()
            source.release(ticket)
            return
    if ticket not in lot.claims or source.env.now >= source.production.end:
        if reserved:
            engine.buffer_spaces[target.store].put(1)
        source.release(ticket)
        return
    move["status"] = "picking"
    yield from source.pick(part, transfer=True)
    if ticket not in lot.claims:
        move["status"] = "expired"
        if reserved:
            engine.buffer_spaces[target.store].put(1)
        return
    move.update(departure=source.env.now, status="moving")
    source.issue(ticket, action="transfer_out")
    yield from engine._transport(part, source.store, target.store)
    if isinstance(target.store, ASRS):
        yield from engine._shuttle(part, target.store, "store")
    move.update(arrival=source.env.now, status="completed")
    target.add(1, lot.name, lot.expires, reserved=reserved)
    target.log("transfer_in", 1, lot=lot.name)
    target.allocate()
