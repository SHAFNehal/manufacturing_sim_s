"""Declarative production plans. Times are elapsed seconds unless labelled otherwise."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from math import isfinite

from .components import Buffer, Combiner, Machine, Sink, Source, Worker
from .exceptions import PlantConfigurationError as Invalid
from .operations import Order


@dataclass(frozen=True)
class ProductionOrder(Order):
    customer: str = ""
    reference: str = ""
    lot_size: int = 1


@dataclass(frozen=True)
class Arrival:
    time: float
    product: str
    quantity: int = 1
    lot: str = ""
    priority: int = 0
    attributes: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RateWindow:
    start: float
    end: float
    rate_per_hour: float
    product: str = ""
    quantity: int = 1


@dataclass
class ArrivalSchedule:
    rows: list[Arrival]
    repeat: float = 0
    delay: float = 0
    max_events: int = 0
    max_units: int = 0

    def __post_init__(self):
        kind = RateWindow if isinstance(self, RateSchedule) else Arrival
        self.rows = [kind(**r) if isinstance(r, dict) else r for r in self.rows]
        check(self)
        last = 0
        for row in self.rows:
            if not isinstance(row, kind):
                raise Invalid("Mixed schedule types.")
            check(row)
            if isinstance(row, RateWindow):
                if row.start < last or row.end > self.repeat > 0:
                    raise Invalid("Overlapping rate windows or window outside cycle.")
                last = row.end
            else:
                if row.time < last or row.time >= self.repeat > 0:
                    raise Invalid("Arrivals must be in sequence within the cycle.")
                last = row.time


class RateSchedule(ArrivalSchedule):
    """Piecewise Poisson arrival intensity."""


@dataclass(frozen=True)
class StockItem:
    sku: str
    location: str
    initial: int = 0
    reorder_point: int = 0
    safety_stock: int = 0
    lot_size: int = 0
    lead_time: float = 0
    unit_cost: float = 0
    lead_time_max: float = 0
    rotation: str = "fifo"
    expires: float = 0
    shelf_life: float = 0
    supplier: str = ""
    storage: str = ""
    picker: str = ""
    pick_time: float = 0


@dataclass(frozen=True)
class Calendar:
    source: str
    start: float
    end: float


@dataclass(frozen=True)
class Trigger:
    event: str
    target: str
    product: str
    quantity: int = 1
    threshold: int = 0
    max_events: int = 1


@dataclass(frozen=True)
class Receipt:
    time: float
    sku: str
    quantity: int
    lot: str = ""

    location: str = ""
    expires: float = 0
    supply: str = "independent"
    supplier: str = ""
    promised: float = 0


@dataclass(frozen=True)
class Supplier:
    """Automatic purchase reliability, extra delay and delivered fraction."""
    name: str
    reliability: float = 1
    delay: float = 0
    fill_rate: float = 1


@dataclass(frozen=True)
class StockAction:
    """Scheduled cycle count, quarantine, clearance, discard or order cancellation."""
    time: float
    action: str
    sku: str = ""
    location: str = ""
    quantity: int = 0
    lot: str = ""
    order: str = ""


@dataclass(frozen=True)
class Transfer:
    """Move unreserved stock between two locations of the same SKU."""
    time: float
    sku: str
    source: str
    destination: str
    quantity: int
    lot: str = ""


@dataclass(frozen=True)
class InventoryPolicy:
    """Dispatch rule for shared sources and disposition of rejected kit siblings."""
    dispatch: str = "ready"
    rejected_kit: str = "hold"



class Inventory(list):
    """Stock accounts keyed by SKU and location. The first location supplies production."""


class BillOfMaterials(dict):
    """Parent SKU to component quantities."""


def check(row):
    for f in fields(row):
        val = getattr(row, f.name)
        if f.type == "int":
            minimum = 1 if f.name == "quantity" and not isinstance(row, StockAction) else 0
            if type(val) is not int or (f.name != "priority" and val < minimum):
                raise Invalid(f"Invalid integer for {f.name}")
        if f.type == "float" and (type(val) not in (float, int) or not isfinite(val) or val < 0):
            raise Invalid(f"Invalid nonnegative number for {f.name}")
        if f.type == "str" and (not isinstance(val, str) or (not val.strip() and f.default != "")):
            raise Invalid(f"Invalid text for {f.name}")
    if isinstance(row, (RateWindow, Calendar)) and row.end <= row.start:
        raise Invalid("Window end must follow start.")
    if isinstance(row, Order) and (row.due < row.release or not row.lot_size):
        raise Invalid("Check order due date and lot size.")
    if isinstance(row, Arrival) and (not isinstance(row.attributes, dict) or
                                     any(not isinstance(k, str) or k.startswith("_") or k in ("order", "stock_lot", "stock_location")
                                         for k in row.attributes)):
        raise Invalid("Invalid or reserved arrival attributes.")
    if isinstance(row, InventoryPolicy) and (row.dispatch not in ("fifo", "ready") or
            row.rejected_kit not in ("hold", "return", "quarantine", "scrap")):
        raise Invalid("Check dispatch and rejected kit policy.")
    if isinstance(row, Supplier) and (row.reliability > 1 or not 0 < row.fill_rate <= 1):
        raise Invalid("Supplier reliability and fill rate must be fractions, with positive fill.")
    if isinstance(row, Receipt) and (row.supply not in ("confirmed", "independent")
                                     or 0 < row.expires <= row.time):
        raise Invalid("Check receipt supply or expiration time.")
    if isinstance(row, StockItem) and row.rotation not in ("fifo", "fefo"):
        raise Invalid("Rotation must be fifo or fefo.")
    if isinstance(row, StockItem) and 0 < row.lead_time_max < row.lead_time:
        raise Invalid("Maximum lead time below minimum.")


TABLES = dict(orders=ProductionOrder, inventory=StockItem, calendars=Calendar,
              triggers=Trigger, injections=Arrival, receipts=Receipt, suppliers=Supplier,
              stock_actions=StockAction, transfers=Transfer, inventory_policy=InventoryPolicy)


@dataclass
class ProductionPlan:
    orders: list = field(default_factory=list)
    bom: dict = field(default_factory=BillOfMaterials)
    inventory: list = field(default_factory=Inventory)
    calendars: list = field(default_factory=list)
    triggers: list = field(default_factory=list)
    injections: list = field(default_factory=list)
    receipts: list = field(default_factory=list)
    schedules: dict = field(default_factory=dict)
    suppliers: list = field(default_factory=list)
    stock_actions: list = field(default_factory=list)
    transfers: list = field(default_factory=list)
    inventory_policy: list = field(default_factory=list)

    @property
    def policy(self):
        """Effective warehouse policy including defaults."""
        return self.inventory_policy[0] if self.inventory_policy else InventoryPolicy()

    def __post_init__(self):
        for key, cls in TABLES.items():
            rows = []
            for i, row in enumerate(getattr(self, key), 2):
                try:
                    item = cls(**(row if isinstance(row, dict) else asdict(row)))
                    check(item)
                    rows.append(item)
                except (Invalid, TypeError, ValueError) as exc:
                    raise Invalid(f"{key} row {i}: {exc}") from exc
            setattr(self, key, rows)
        self.schedules = {s: decode_schedule(v) for s, v in self.schedules.items()}
        if len(self.inventory_policy) > 1:
            raise Invalid("Supply only one inventory policy.")
        if len({(r.sku, r.location) for r in self.inventory}) != len(self.inventory):
            raise Invalid("Duplicate sku and location in production plan.")
        for key, rows in (("name", self.orders), ("name", self.suppliers)):
            if len({getattr(r, key) for r in rows}) != len(rows):
                raise Invalid(f"Duplicate {key} in production plan.")
        seen = set()

        def visit(name, path):
            if name in path:
                raise Invalid(f"Cyclic BOM at {name}")
            if name in seen or name not in self.bom:
                return
            recipe = self.bom[name]
            if not isinstance(recipe, dict) or not recipe:
                raise Invalid(f"Missing recipe for {name}")
            for child, qty in recipe.items():
                if type(qty) is not int or qty < 1:
                    raise Invalid(f"Invalid BOM quantity for {child}")
                visit(child, path | {name})
            seen.add(name)

        for parent in self.bom:
            visit(parent, set())

    def to_dict(self):
        """Return nested configuration data for a saved model."""
        return dict(asdict(self), schedules={s: encode_schedule(v) for s, v in self.schedules.items()})

    @classmethod
    def from_records(cls, records):
        """Build a validated plan from a mapping of table names to lists of records."""
        from .tables import from_records
        return from_records(records)

    @classmethod
    def from_csv(cls, folder):
        """Read the UTF-8 production tables in a local folder."""
        from .tables import from_csv
        return from_csv(folder)

    def to_records(self):
        """Return editable row dictionaries grouped by table name."""
        from .tables import to_records
        return to_records(self)

    def to_csv(self, folder):
        """Write every planning table including headers for empty templates."""
        from .tables import to_csv
        return to_csv(self, folder)

    def inject(self, time, product, quantity=1, **kwargs):
        """Schedule external demand before simulation. Optional fields include lot, attributes and priority."""
        row = Arrival(time, product, quantity, **kwargs)
        check(row)
        self.injections.append(row)

    def check_project_limits(self, duration):
        """Bound generated work before a desktop or assistant job can start."""
        from functools import lru_cache
        from math import ceil

        @lru_cache(None)
        def size(sku):
            return 1 + sum(q * size(c) for c, q in self.bom.get(sku, {}).items())

        total = sum(o.quantity * size(o.product) for o in self.orders)
        total += sum(t.quantity * t.max_events for t in self.triggers)
        total += sum(i.quantity for i in self.injections + self.transfers)
        for item in self.inventory:
            if item.lot_size:
                total += (item.reorder_point + item.safety_stock) // item.lot_size + 1
        for schedule in self.schedules.values():
            cycles = ceil(duration / schedule.repeat) if schedule.repeat else 1
            if cycles > 100000:
                raise Invalid("Use a longer schedule cycle.")
            total += cycles * sum(r.quantity * (ceil((r.end-r.start)*r.rate_per_hour/3600)
                                               if isinstance(r, RateWindow) else 1)
                                  for r in schedule.rows)
        if total > 100000:
            raise Invalid("Reduce planned work to at most 100000 units including components.")

    def validate(self, plant):
        """Check stock references, release conflicts and assembly routes against a plant."""
        # Recheck edits made to public lists and recipes after construction.
        self.__post_init__()
        products = {p.name: p.route for p in plant.products}
        sources = {s.name: s for s in plant.components if isinstance(s, Source)}
        machines = {s.name for s in plant.components if isinstance(s, Machine)}
        stock = {r.sku for r in self.inventory}
        orders = {o.name for o in self.orders}
        if plant.operations.orders or plant.operations.stock:
            raise Invalid("Move legacy orders and stock into the production plan.")
        if any(not r for r in products.values()):
            raise Invalid("Each product requires a route.")
        supplies = {m.cycle.consumable for m in plant.components if isinstance(m, Machine) and m.cycle.consumable}
        if not stock <= (products.keys() | supplies) or any(r.sku not in stock for r in self.receipts):
            raise Invalid("Unknown inventory product or receipt account.")
        bins = {(i.sku, i.location): i for i in self.inventory}
        names = {c.name: c for c in plant.components}
        suppliers = {s.name for s in self.suppliers}
        occupied = {}
        self.transfer_edges = set()
        for item in self.inventory:
            if item.supplier and item.supplier not in suppliers:
                raise Invalid(f"Unknown supplier {item.supplier}.")
            if item.storage:
                store = names.get(item.storage)
                if not isinstance(store, Buffer):
                    raise Invalid(f"Unknown storage buffer or ASRS {item.storage}.")
                occupied[store] = occupied.get(store, 0) + item.initial
                if store.capacity and occupied[store] > store.capacity:
                    raise Invalid(f"Opening stock exceeds capacity of {item.storage}.")
            if item.picker:
                worker = names.get(item.picker)
                if (not item.storage or not item.pick_time or not isinstance(worker, Worker)
                        or not (worker.has_skill("picking") or worker.has_skill("transport"))):
                    raise Invalid("Picking requires storage, positive time and a qualified picker.")
            elif item.pick_time:
                raise Invalid("Specify a picker for pick_time.")
        for row in self.receipts + self.stock_actions:
            if isinstance(row, StockAction):
                if row.action == "cancel":
                    if row.order not in orders:
                        raise Invalid("Unknown order to cancel.")
                    continue
                if row.action not in ("count", "quarantine", "clear", "discard"):
                    raise Invalid("Unknown stock action.")
            if row.sku not in stock or (row.location and (row.sku, row.location) not in bins):
                raise Invalid("Unknown SKU or storage location.")
        for move in self.transfers:
            a = bins.get((move.sku, move.source))
            b = bins.get((move.sku, move.destination))
            if not a or not b or a is b or not a.storage or not b.storage or a.storage == b.storage:
                raise Invalid("Transfers require two distinct physical stores for the same SKU.")
            self.transfer_edges.add((names[a.storage], names[b.storage]))
        for sku, recipe in self.bom.items():
            station = products.get(sku, [None])[0]
            if (not isinstance(station, Combiner) or station.recipe != recipe or
                    getattr(station.output_product, "name", station.output_product) != sku or
                    any(products.get(c, [None])[-1] is not station for c in recipe)):
                raise Invalid(f"Check combiner, input routes and BOM for {sku}.")
        controlled = set()
        visited = set()

        def require(sku):
            if sku in visited:
                return
            visited.add(sku)
            route = products.get(sku)
            if not route:
                raise Invalid(f"Unknown product {sku}")
            if sku in self.bom:
                for child in self.bom[sku]:
                    require(child)
            elif isinstance(route[0], Source):
                controlled.add(route[0].name)
            else:
                raise Invalid(f"Missing BOM or source for {sku}")

        for o in self.orders:
            require(o.product)
            if not isinstance(products[o.product][-1], Sink):
                raise Invalid(f"{o.product} must ship to a sink.")
        self.controlled = controlled
        # An assembled child occupies one slot while its siblings are made.
        self.slots = {}
        def slots(name):
            if name not in self.slots:
                used, peak = 0, 1
                for depth, count in sorted(((slots(c), n) for c, n in self.bom.get(name, {}).items()),
                                           reverse=True):
                    peak = max(peak, used + count - 1 + depth)
                    used += count
                self.slots[name] = peak
            return self.slots[name]

        if plant.conwip_limit and any(slots(o.product) > plant.conwip_limit for o in self.orders):
            raise Invalid("CONWIP limit cannot admit a complete kit.")
        for name in [*self.schedules, *(c.source for c in self.calendars)]:
            if name not in sources:
                raise Invalid(f"Unknown source {name}")
        for name, src in sources.items():
            plan = self.schedules.get(name, src.arrival_plan)
            if plan is None:
                continue
            if not isinstance(plan, ArrivalSchedule):
                raise Invalid(f"Use ArrivalSchedule or RateSchedule for {name}.")
            plan.__post_init__()
            if name in controlled or (src.arrival_plan and name in self.schedules):
                raise Invalid(f"Conflicting release plans for {name}. Use a calendar for orders.")
            for row in plan.rows:
                if row.product and products.get(row.product, [None])[0] is not src:
                    raise Invalid(f"Wrong source for {row.product}")
        for row in [*self.injections, *self.triggers]:
            origin = products.get(row.product, [None])[0]
            if not isinstance(origin, Source) or origin.name in controlled:
                raise Invalid(f"Invalid event source for {row.product}")
        for t in self.triggers:
            if not t.max_events or t.target not in dict(machine=machines, inventory=stock,
                                                       fulfilled=orders).get(t.event, ()):
                raise Invalid(f"Invalid trigger {t.event} on {t.target}")


def encode_schedule(value):
    return dict(asdict(value), kind=type(value).__name__)


def decode_schedule(value):
    if isinstance(value, ArrivalSchedule):
        return value
    data = dict(value)
    cls = {"RateSchedule": RateSchedule, "ArrivalSchedule": ArrivalSchedule}.get(data.pop("kind", ""))
    if not cls:
        raise Invalid("Unknown arrival schedule.")
    return cls(**data)
