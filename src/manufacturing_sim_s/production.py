"""Run-local release queues. Demand clocks run independently of physical admission."""
from collections import Counter, defaultdict
from heapq import heappop, heappush
from dataclasses import asdict, dataclass

import simpy

from .equipment import output_factor
from .inventory import Account, transfer
from .components import Part, Source
from .planning import Arrival, ProductionPlan, RateSchedule


@dataclass
class Request:
    row: Arrival
    log: dict
    order: object = None
    kit: str = ""
    stock: object = None
    admitted: object = None


def arrivals(plan, horizon, rng, choose):
    """Yield ordered batches, never scheduling a timeout beyond the horizon."""
    offset = plan.delay
    units = events = 0
    while offset < horizon and plan.rows:
        for row in plan.rows:
            if isinstance(plan, RateSchedule):
                if not row.rate_per_hour:
                    continue
                interval = 3600 / row.rate_per_hour
                time = offset + row.start + rng.exponential(interval)
                end = min(horizon, offset + row.end)
            else:
                time = offset + row.time
                end = horizon
            while time < end:
                count = min(row.quantity, plan.max_units - units) if plan.max_units else row.quantity
                if isinstance(plan, RateSchedule):
                    yield Arrival(time, row.product or choose(), count)
                else:
                    yield Arrival(**dict(asdict(row), time=time, quantity=count))
                events += 1
                units += count
                if events == plan.max_events or units == plan.max_units:
                    return
                if not isinstance(plan, RateSchedule):
                    break
                time += rng.exponential(interval)
        if not plan.repeat:
            return
        offset += plan.repeat


class Production:
    def __init__(self, engine, rng):
        self.engine = engine
        self.env = engine.env
        self.end = engine.duration
        self.plan = engine.plant.production_plan or ProductionPlan()
        self.plan.validate(engine.plant)
        self.rng, self.supply_rng = rng
        self.products = {p.name: p for p in engine.plant.products}
        self.queues = defaultdict(lambda: simpy.Store(self.env))
        self.events = Counter()
        self.ready = defaultdict(list)
        self.sequence = 0
        self.inputs = []
        self.archive = []
        self.windows = defaultdict(list)
        for c in self.plan.calendars:
            self.windows[c.source].append((c.start, c.end))
        self.managed = set(self.plan.controlled) | set(self.windows) | set(self.plan.schedules)
        self.event_sources = {self.products[r.product].route[0].name
                              for r in self.plan.triggers + self.plan.injections}

        self.parents = {}
        self.kits = {}
        self.kit_queue = simpy.PriorityStore(self.env)
        self.constrained = engine.conwip_tokens is not None and bool(self.plan.bom)
        self.orders = {o.name: o for o in self.plan.orders}
        self.shipped = Counter()
        self.components = {c.name: c for c in engine.plant.components}
        self.suppliers = {r.name: r for r in self.plan.suppliers}
        self.deliveries = []
        self.moves = []
        self.cutoff = self.env.event()
        self.bins = {(i.sku, i.location): Account(self, i) for i in self.plan.inventory}
        self.accounts = {}
        for (sku, _), account in self.bins.items():
            self.accounts.setdefault(sku, account)
        self.failed = {}
        self.cancelled = set()
        self.dispositions = []
        self.blocked = {}
        self.managed.update(self.products[k].route[0].name for k in self.accounts if k in self.products)

    def start(self, sources):
        for r in self.plan.receipts:
            account = self.bins[r.sku, r.location] if r.location else self.accounts[r.sku]
            account.schedule(r.time, r.quantity, r.lot, r.quantity if r.supply == "confirmed" else 0,
                             r.supplier, r.promised or r.time, r.expires)
        for action in self.plan.stock_actions:
            self.env.process(self.act(action))
        for row in self.plan.transfers:
            self.env.process(transfer(self, row))
        self.env.process(self.boot(sources))

    def act(self, row):
        if row.time >= self.end:
            return
        if row.time:
            yield self.env.timeout(row.time)
        if row.action == "cancel":
            self.cancel(row.order)
        else:
            account = self.bins[row.sku, row.location] if row.location else self.accounts[row.sku]
            account.adjust(row)

    def boot(self, sources):
        # Start inbound receipts before demand, including initial receipts at zero.
        for account in self.bins.values():
            account.allocate()
        yield self.env.timeout(0)
        if self.constrained:
            self.env.process(self.admit_kits())
        self.env.process(self.release_orders())
        for source in sources:
            if source.arrival_plan or source.name in self.managed | self.event_sources:
                self.env.process(self.admit(source))
                plan = self.plan.schedules.get(source.name, source.arrival_plan)
                if plan is not None:
                    self.env.process(self.stream(source, plan))
                elif source.name not in self.plan.controlled | self.event_sources:
                    self.env.process(self.interval(source))
            else:
                self.env.process(self.engine._generate(source))
        self.env.process(self.feed(sorted(self.plan.injections, key=lambda r: r.time), "injection"))

    def cancel(self, order):
        """Stop unreleased work and recover staged components. Launched final work drains."""
        self.cancelled.add(order)
        for unit, kit in self.kits.items():
            if kit["order"] == order:
                self.reject(unit, "return")

    def reject(self, unit, action=None):
        if not unit or unit in self.failed:
            return
        self.failed[unit] = action or self.plan.policy.rejected_kit
        kit = self.kits[unit]
        for job in kit["requests"]:
            if job.stock is not None:
                account = self.accounts[job.row.product]
                account.release(job.stock)
                account.allocate()
        for staging in self.engine.combiner_staging.values():
            for queue in staging.values():
                for sibling in list(queue):
                    if sibling.attributes.get("_unit") == unit:
                        queue.remove(sibling)
                        self.recover(sibling)

    def recover(self, part):
        from .planning import StockItem
        unit = part.attributes["_unit"]
        action = self.failed[unit]
        engine = self.engine
        sku = part.product.name
        row = dict(unit=unit, sku=sku, part=part.part_id, time=self.env.now, action=action)
        self.dispositions.append(row)
        if action == "hold":
            return
        if action == "scrap":
            part.scrap_reason = "Rejected kit disposition"
            engine._scrap(part)
            return
        account = self.accounts.get(sku)
        if account is None:
            key = sku, "Recovery"
            if key not in self.bins:
                self.bins[key] = Account(self, StockItem(*key))
            account = self.bins[key]
        if account.store:
            space = engine.buffer_spaces[account.store]
            if space is not None and space.level < 1:
                row["action"] = "hold (store full)"
                return
        lot = part.attributes.get("stock_lot", part.part_id)
        account.add(1, lot, part.attributes.get("_expires", 0), held=action == "quarantine")
        account.log("returned", 1, part.attributes["order"], lot)
        part.attributes.update(_consumed_at=self.env.now, _returned=True)
        if engine.record_traces:
            part.record(self.env.now, "returned", resource=account.item.location)
        engine._return_cards(part)
        if engine.conwip_tokens is not None:
            engine.conwip_tokens.put(1)
        engine.metrics.wip.update(self.env.now, engine.metrics.wip.value - 1,
                                  record_timeline=engine.record_traces)
        account.allocate()

    def release_orders(self):
        for order in sorted(self.plan.orders, key=lambda o: (o.release, -o.priority, o.due)):
            if order.release >= self.end:
                return
            if order.release > self.env.now:
                yield self.env.timeout(order.release - self.env.now)
            if order.name in self.cancelled:
                continue
            route = self.products[order.product].route
            width = output_factor(route) if isinstance(route[0], Source) else 1
            for index in range(0, order.quantity, width):
                lot = f"{order.name}-{index // order.lot_size + 1}"
                unit = f"{order.name}/{index}"
                self.kits[unit] = dict(order=order.name, unit=unit, lot=lot, requests=[], ready=None)
                self.require(order, order.product, "", lot, unit)
                if width > 1:
                    request = self.kits[unit]["requests"][0]
                    request.row.attributes["_targets"] = [
                        f"{order.name}/{j}" for j in range(index, min(index + width, order.quantity))]
                self.env.process(self.prepare(order, self.kits[unit], len(self.kits)))

    def prepare(self, order, kit, index):
        jobs = kit["requests"]
        for job in jobs:
            if job.stock is not None:
                yield job.stock
        if kit["unit"] in self.failed:
            return
        kit["ready"] = self.env.now
        if self.constrained:
            self.kit_queue.put((-order.priority, order.due, index, jobs))

    def admit_kits(self):
        # Under a physical WIP cap, send deeper requirements first. Interleaving
        # incomplete kits can take every token before any kit can be assembled.
        while self.env.now < self.end:
            _, _, _, jobs = yield self.kit_queue.get()
            for job in jobs:
                if job.row.attributes["_unit"] in self.failed:
                    break
                origin = self.products[job.row.product].route[0]
                if isinstance(origin, Source):
                    job.admitted = self.env.event()
                    self.queues[origin].put(job)
                    yield job.admitted
                else:
                    yield from self.pick(job)
                if self.env.now >= self.end:
                    return

    def require(self, order, sku, parent, lot, unit):
        product = self.products[sku]
        account = self.accounts.get(sku)
        if isinstance(product.route[0], Source):
            row = Arrival(self.env.now, sku, lot=lot, priority=order.priority,
                          attributes={"_unit": unit})
            self.enqueue(row, "order", order, parent)
        elif account and account.available:
            ready = account.reserve(order.name, unit)
            row = Arrival(self.env.now, sku, lot=lot, attributes={"_unit": unit})
            job = Request(row, {}, order, parent, ready)
            self.kits[unit]["requests"].append(job)
            if not self.constrained:
                self.env.process(self.pick(job))
        else:
            kit = str(len(self.parents) + 1)
            self.parents[kit] = parent
            recipe = self.plan.bom[sku]
            children = sorted(recipe, key=lambda name: -self.plan.slots[name]) if self.constrained else recipe
            for child in children:
                count = recipe[child]
                for _ in range(count):
                    self.require(order, child, kit, lot, unit)

    def pick(self, job):
        """Take finished stock at shipping or a prebuilt component at the assembly point."""
        order, parent, lot = job.order, job.kit, job.row.lot
        product, unit = self.products[job.row.product], job.row.attributes["_unit"]
        engine = self.engine
        while True:
            yield job.stock
            if engine.conwip_tokens is not None:
                yield engine.conwip_tokens.get(1)
            if self.env.now < self.end and self.valid_stock(job):
                break
            if engine.conwip_tokens is not None:
                engine.conwip_tokens.put(1)
            if unit in self.failed or self.env.now >= self.end:
                return
        stock_lot = job.stock.value.name
        self.accounts[product.name].issue(job.stock, order.name, "issued" if parent else "shipped")
        part = Part(product, self.env.now, product.route[-1], route_index=len(product.route)-1,
                    priority=order.priority, due_time=order.due,
                    attributes=dict(product.attributes, order=order.name, lot=lot,
                                    stock_lot=stock_lot, _unit=unit, _kit=parent))
        engine.parts.append(part)
        engine.metrics.wip.update(self.env.now, engine.metrics.wip.value + 1,
                                  record_timeline=engine.record_traces)
        if engine.record_traces:
            part.record(self.env.now, "created", resource=part.current_location.name, product=product.name)
        self.env.process(self.begin(part, job))

    def choose(self, source):
        products, weights = self.engine._products_for_source(source)
        routing = self.engine.extensions.get(("routing", source))
        if routing:
            i = routing(released=self.engine.metrics.sources[source.name].units_released,
                        routes=len(products), now=self.env.now, random=self.engine.rng_extensions.random())
        else:
            i = self.rng.choice(len(products), p=weights)
        return products[int(i)].name

    def interval(self, source):
        while True:
            self.enqueue(Arrival(self.env.now, self.choose(source), source.batch_size), "interval")
            delay = source.arrivals.sample(self.rng)
            if self.env.now + delay >= self.end:
                return
            yield self.env.timeout(delay)

    def stream(self, source, schedule):
        yield from self.feed(arrivals(schedule, self.end, self.rng, lambda: self.choose(source)), "schedule")

    def feed(self, rows, cause):
        for row in rows:
            if row.time >= self.end:
                return
            if row.time > self.env.now:
                yield self.env.timeout(row.time - self.env.now)
            self.enqueue(row, cause)

    def signal(self, event, target, previous=None, current=None):
        if self.env.now >= self.end:
            return
        for i, t in enumerate(self.plan.triggers):
            if (t.event, t.target) != (event, target) or self.events[i] >= t.max_events:
                continue
            if previous is not None and not previous > t.threshold >= current:
                continue
            self.events[i] += 1
            # Queue the cause first, even when its reservation fires a trigger
            # for another unit at the same source and simulation time.
            self.env.process(self.feed([Arrival(self.env.now, t.product, t.quantity)], event))

    def enqueue(self, row, cause, order=None, kit="", stock=None):
        source = self.products[row.product].route[0]
        log = dict(asdict(row), source=source.name, cause=cause, released=0,
                   order=order.name if order else "", first_release=None, last_release=None)
        self.inputs.append(log)
        account = self.accounts.get(row.product)
        for _ in range(row.quantity):
            ready = stock or (account.reserve(log["order"], row.attributes.get("_unit", "")) if account else None)
            request = Request(row, log, order, kit, ready)
            if order:
                self.kits[row.attributes["_unit"]]["requests"].append(request)
                if not self.constrained:
                    self.sequence += 1
                    self.env.process(self.offer(source, request, self.sequence))
            elif self.plan.policy.dispatch == "ready":
                self.env.process(self.offer_when_ready(source, request))
            else:
                self.queues[source].put(request)

    def offer_when_ready(self, source, request):
        if request.stock is not None and not request.stock.triggered:
            yield request.stock
        self.queues[source].put(request)

    def valid_stock(self, request):
        if request.row.attributes.get("_unit") in self.failed:
            return False
        if request.stock is None:
            return True
        ticket = request.stock
        lot = ticket.value
        if not lot or ticket.unit in self.failed or self.env.now >= self.end:
            return False
        if ticket in lot.claims and (not lot.expires or lot.expires > self.env.now):
            return True
        # A reservation may expire while a calendar, WIP gate or kanban is closed.
        request.stock = self.accounts[request.row.product].reserve(ticket.order, ticket.unit)
        return False

    def offer(self, source, request, sequence):
        if request.stock is not None:
            yield request.stock
        if request.row.attributes["_unit"] in self.failed:
            return
        heappush(self.ready[source], (-request.order.priority, request.order.due, sequence, request))
        self.queues[source].put(None)

    def opening(self, source):
        now = self.env.now
        windows = self.windows[source.name]
        return min((max(now, a) for a, b in windows if b > now), default=self.end) if windows else now

    def admit(self, source):
        engine = self.engine
        retry = None
        while self.env.now < self.end:
            if retry is None:
                request = yield self.queues[source].get()
            else:
                request, retry = retry, None
            if request is not None and request.stock is not None and not request.stock.triggered:
                self.blocked[source.name] = request.row.product
                yield request.stock
                self.blocked.pop(source.name, None)
            if self.env.now < self.end:
                start = self.opening(source)
                if start >= self.end:
                    return
                if start > self.env.now:
                    yield self.env.timeout(start - self.env.now)
                cards = set()
                if engine.conwip_tokens is not None:
                    yield engine.conwip_tokens.get(1)
                yield from engine._acquire_kanban_upstream(source, cards)
                start = self.opening(source)
                if start >= self.end:
                    if engine.conwip_tokens is not None:
                        engine.conwip_tokens.put(1)
                    for loop in cards:
                        engine.kanban_tokens[loop].put(1)
                    return
                if start > self.env.now:
                    yield self.env.timeout(start - self.env.now)
                if request is None:
                    request = heappop(self.ready[source])[-1]
                if self.valid_stock(request):
                    self.release(source, request, cards)
                else:
                    if engine.conwip_tokens is not None:
                        engine.conwip_tokens.put(1)
                    for loop in cards:
                        engine.kanban_tokens[loop].put(1)
                    if request.row.attributes.get("_unit") not in self.failed and self.env.now < self.end:
                        if request.order and not self.constrained:
                            self.sequence += 1
                            self.env.process(self.offer(source, request, self.sequence))
                        elif self.plan.policy.dispatch == "ready":
                            self.env.process(self.offer_when_ready(source, request))
                        else:
                            retry = request
                        continue
                if request.admitted is not None:
                    request.admitted.succeed()

    def release(self, source, request, cards):
        engine = self.engine
        row, log = request.row, request.log
        product = self.products[row.product]
        now = self.env.now
        stats = engine.metrics.sources[source.name]
        if not log["released"]:
            stats.batches_released += 1
            log["first_release"] = now
        log["released"] += 1
        log["last_release"] = now
        stats.units_released += 1
        stats.product_mix[row.product] = stats.product_mix.get(row.product, 0) + 1
        attrs = dict(product.attributes)
        attrs.update(row.attributes)
        attrs["lot"] = row.lot
        if request.stock is not None:
            attrs["stock_lot"] = request.stock.value.name
            self.accounts[row.product].issue(request.stock, log["order"])
        due = now + product.due_time_offset if product.due_time_offset is not None else None
        part = Part(product=product, created_time=now, current_location=source,
                    attributes=attrs, priority=row.priority or product.priority, due_time=due)
        if request.order:
            part.attributes.update(order=request.order.name, _kit=request.kit)
            part.due_time = request.order.due
            part.priority = request.order.priority
        if cards:
            engine.held_cards[part] = cards
        if engine.record_traces:
            part.record(now, "created", resource=source.name, product=product.name)
        engine.metrics.log(now, "created", part_id=part.part_id, product=product.name, resource=source.name)
        engine.parts.append(part)
        engine.metrics.wip.update(now, engine.metrics.wip.value + 1, record_timeline=engine.record_traces)
        self.env.process(self.begin(part, request))

    def begin(self, part, request):
        if request.stock is not None:
            account = self.accounts[part.product.name]
            part.attributes["stock_location"] = account.item.location
            part.attributes["_expires"] = request.stock.value.expires
            yield from account.pick(part)
        yield from self.engine._flow(part)
