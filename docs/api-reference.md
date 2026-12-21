# API Reference

For the optional `manufacturing_sim_s.ai` package, see [AI projects in Python](ai-projects.md), [draft fields](plant-drafts.md#draft-format) and [extension rules](addons.md).

See [production machines](machines.md) for equipment profiles and rates per minute.

See [production planning](production-planning.md) for release schedules, inventory and assemblies.

See the [operations study](operations-study.md) for complete examples, fleet defaults, cost assumptions and assessment formulas.

All names below are importable directly from `manufacturing_sim_s`. Times are seconds, distances are feet, and speeds are feet per second.

## `ProductionPlan`

```python
ProductionPlan(orders: 'list' = <factory>, bom: 'dict' = <factory>, inventory: 'list' = <factory>, calendars: 'list' = <factory>, triggers: 'list' = <factory>, injections: 'list' = <factory>, receipts: 'list' = <factory>, schedules: 'dict' = <factory>, suppliers: 'list' = <factory>, stock_actions: 'list' = <factory>, transfers: 'list' = <factory>, inventory_policy: 'list' = <factory>) -> None
```

Configure orders, stock, source schedules, calendars and events together.

**Example**

```python
plan = ProductionPlan.from_csv("factory_data")
```

### `ProductionPlan.check_project_limits(self, duration)`

*Method.* Bound generated work before a desktop or assistant job can start.

**Example**

```python
plan.check_project_limits(3600)
```

### `ProductionPlan.from_csv(folder)`

*Method.* Read the UTF-8 production tables in a local folder.

**Example**

```python
plan = ProductionPlan.from_csv("factory_data")
```

### `ProductionPlan.from_records(records)`

*Method.* Build a validated plan from a mapping of table names to lists of records.

**Example**

```python
plan = ProductionPlan.from_records({"orders": []})
```

### `ProductionPlan.inject(self, time, product, quantity=1, **kwargs)`

*Method.* Schedule external demand before simulation. Optional fields include lot, attributes and priority.

**Example**

```python
plan.inject(120, "Tube", 3)
```

### `ProductionPlan.policy`

*Property.* Effective warehouse policy including defaults.

**Example**

```python
value = plan.policy
```

### `ProductionPlan.to_csv(self, folder)`

*Method.* Write every planning table including headers for empty templates.

**Example**

```python
plan.to_csv("factory_data")
```

### `ProductionPlan.to_dict(self)`

*Method.* Return nested configuration data for a saved model.

**Example**

```python
value = plan.to_dict()
```

### `ProductionPlan.to_records(self)`

*Method.* Return editable row dictionaries grouped by table name.

**Example**

```python
value = plan.to_records()
```

### `ProductionPlan.validate(self, plant)`

*Method.* Check stock references, release conflicts and assembly routes against a plant.

**Example**

```python
plan.validate(plant)
```

## `ProductionOrder`

```python
ProductionOrder(name: 'str', product: 'str', quantity: 'int', due: 'float', release: 'float' = 0, priority: 'int' = 0, customer: 'str' = '', reference: 'str' = '', lot_size: 'int' = 1) -> None
```

Request a finished product. Larger priorities release first among eligible orders.

**Example**

```python
order = ProductionOrder("Rush", "Kit", 20, due=3600, priority=2)
```

## `StockItem`

```python
StockItem(sku: 'str', location: 'str', initial: 'int' = 0, reorder_point: 'int' = 0, safety_stock: 'int' = 0, lot_size: 'int' = 0, lead_time: 'float' = 0, unit_cost: 'float' = 0, lead_time_max: 'float' = 0, rotation: 'str' = 'fifo', expires: 'float' = 0, shelf_life: 'float' = 0, supplier: 'str' = '', storage: 'str' = '', picker: 'str' = '', pick_time: 'float' = 0) -> None
```

One account per SKU and location. The first location supplies production. A positive lot size enables replenishment.

**Example**

```python
item = StockItem("Bearing", "Stores", initial=20)
```

## `Inventory`

```python
Inventory(iterable=(), /)
```

Stock accounts keyed by SKU and location. The first location supplies production.

**Example**

```python
stock = Inventory([StockItem("Bearing", "Stores", 20)])
```

## `BillOfMaterials`

```python
BillOfMaterials
```

Parent SKU to component quantities.

**Example**

```python
bom = BillOfMaterials({"Kit": {"Bearing": 2}})
```

## `Arrival`

```python
Arrival(time: 'float', product: 'str', quantity: 'int' = 1, lot: 'str' = '', priority: 'int' = 0, attributes: 'dict' = <factory>) -> None
```

Demand for a named product at an absolute time in seconds.

**Example**

```python
batch = Arrival(0, "Tube", 20)
```

## `ArrivalSchedule`

```python
ArrivalSchedule(rows: 'list[Arrival]', repeat: 'float' = 0, delay: 'float' = 0, max_events: 'int' = 0, max_units: 'int' = 0) -> None
```

Timed batches in input order. Zero repeat runs the table once.

**Example**

```python
schedule = ArrivalSchedule([Arrival(0, "Tube", 20)], repeat=600)
```

## `RateSchedule`

```python
RateSchedule(rows: 'list[Arrival]', repeat: 'float' = 0, delay: 'float' = 0, max_events: 'int' = 0, max_units: 'int' = 0) -> None
```

Piecewise Poisson arrival intensity.

**Example**

```python
schedule = RateSchedule([RateWindow(0, 7200, 45, "Tube")])
```

## `RateWindow`

```python
RateWindow(start: 'float', end: 'float', rate_per_hour: 'float', product: 'str' = '', quantity: 'int' = 1) -> None
```

Poisson batch intensity per hour between start and end.

**Example**

```python
window = RateWindow(0, 7200, 45, "Tube")
```

## `Calendar`

```python
Calendar(source: 'str', start: 'float', end: 'float') -> None
```

Source admission window from start inclusive to end exclusive.

**Example**

```python
window = Calendar("Receiving", 300, 3600)
```

## `Trigger`

```python
Trigger(event: 'str', target: 'str', product: 'str', quantity: 'int' = 1, threshold: 'int' = 0, max_events: 'int' = 1) -> None
```

Generate bounded demand after a machine completion, inventory threshold crossing or order fulfillment.

**Example**

```python
trigger = Trigger("machine", "Press", "Tray", max_events=8)
```

## `Receipt`

```python
Receipt(time: 'float', sku: 'str', quantity: 'int', lot: 'str' = '', location: 'str' = '', expires: 'float' = 0, supply: 'str' = 'independent', supplier: 'str' = '', promised: 'float' = 0) -> None
```

Add a dated external delivery to a stock account.

**Example**

```python
delivery = Receipt(600, "Bearing", 12)
```

## `Supplier`

```python
Supplier(name: 'str', reliability: 'float' = 1, delay: 'float' = 0, fill_rate: 'float' = 1) -> None
```

Set on-time probability, late delay and the fraction supplied per automatic purchase.

**Example**

```python
vendor = Supplier("Foundry", reliability=0.9, delay=600)
```

## `StockAction`

```python
StockAction(time: 'float', action: 'str', sku: 'str' = '', location: 'str' = '', quantity: 'int' = 0, lot: 'str' = '', order: 'str' = '') -> None
```

Schedule a count, quarantine, clear, discard or order cancellation.

**Example**

```python
check = StockAction(60, "count", "Bearing", "Stores", 8)
```

## `Transfer`

```python
Transfer(time: 'float', sku: 'str', source: 'str', destination: 'str', quantity: 'int', lot: 'str' = '') -> None
```

Move free stock between connected storage locations using the assigned transport.

**Example**

```python
move = Transfer(10, "Bearing", "Stores", "Line", 2)
```

## `InventoryPolicy`

```python
InventoryPolicy(dispatch: 'str' = 'ready', rejected_kit: 'str' = 'hold') -> None
```

Choose ready or fifo dispatch and how to handle rejected kit siblings.

**Example**

```python
policy = InventoryPolicy(dispatch="ready", rejected_kit="return")
```

## `Costs`

```python
Costs(price: 'float' = 25, material: 'float' = 5, purchase: 'float' = 10000, installation: 'float' = 1000, life_hours: 'float' = 20000, wage: 'float' = 25, handling: 'float' = 8, holding: 'float' = 0.05, scrap: 'float' = 3, rework: 'float' = 2, electricity: 'float' = 0.12, idle_kw: 'float' = 0.4, state_kw: 'dict[str, float]' = <factory>, maintenance: 'float' = 30, lost_output: 'float' = 0, annual_hours: 'float' = 2000) -> None
```

Illustrative USD rates. Hourly rates use elapsed observation hours.

**Example**

```python
costs = Costs(price=18, purchase=12000)
```

## `Target`

```python
Target(metric: 'str', operator: 'str', threshold: 'float', points: 'float' = 1, required: 'bool' = False) -> None
```

One grading criterion. Use <=, >= or ==. A failed required criterion cancels the total score.

**Example**

```python
target = Target("units_produced", ">=", 14, points=6)
```

## `export_comparison`

```python
export_comparison(scenarios, path='outputs/animations/comparison.html', *, metrics=None, costs=None)
```

Compare run, planning or economic metrics. Replays use the first run of each group.

**Example**

```python
export_comparison([rep_a, rep_b], "outputs/animations/designs.html")
```

## `Operations`

```python
Operations(orders: 'list[Order]' = <factory>, stock: 'dict[str, Stock]' = <factory>, batches: 'dict[str, Batch]' = <factory>, maintenance: 'dict[str, Maintenance]' = <factory>, inspection: 'dict[str, Inspection]' = <factory>, traffic: 'bool' = True, battery: 'bool' = True, range_ft: 'float' = 50000, reserve: 'float' = 0.1, charge_seconds: 'float' = 900, chargers: 'int' = 1, station: 'tuple[float, float] | None' = None) -> None
```

Plant-wide fleet constraints and named production rules. Traffic reservations and AGV charging default to enabled.

**Example**

```python
rules = Operations(batches={"Oven": Batch(2, 4)}, chargers=2)
```

### `Operations.from_dict(data)`

*Method.* Construct operations and nested rules from a JSON-compatible mapping.

**Example**

```python
rules = Operations.from_dict({"chargers": 2})
```

### `Operations.validate(self, plant)`

*Method.* Check policy parameters and plant references. Plant validation calls this automatically.

**Example**

```python
rules.validate(plant)
```

## `Order`

```python
Order(name: 'str', product: 'str', quantity: 'int', due: 'float', release: 'float' = 0, priority: 'int' = 0) -> None
```

Request a product quantity with absolute release and due times in seconds. Larger priorities release first.

**Example**

```python
order = Order("Rush", "Plate", quantity=4, due=120, priority=5)
```

## `Batch`

```python
Batch(minimum: 'int' = 2, maximum: 'int' = 4) -> None
```

Minimum and maximum same-product units per machine cycle. A short final group stays unfinished.

**Example**

```python
batch = Batch(minimum=2, maximum=4)
```

## `Stock`

```python
Stock(initial: 'int' = 20, reorder_point: 'int' = 5, safety_stock: 'int' = 2, lot: 'int' = 20, lead_time: 'float' = 60) -> None
```

Source inventory replenishment. The trigger is reorder point plus safety stock.

**Example**

```python
stock = Stock(initial=6, reorder_point=1, safety_stock=1, lot=6, lead_time=45)
```

## `Maintenance`

```python
Maintenance(interval: 'float' = 3600, duration: 'float' = 120) -> None
```

Service a machine slot before its next cycle once the interval has elapsed.

**Example**

```python
service = Maintenance(interval=120, duration=18)
```

## `Inspection`

```python
Inspection(defect: 'float' = 0.02, detection: 'float' = 0.95) -> None
```

Per-visit defect probability and conditional detection probability. Detected units go to scrap.

**Example**

```python
inspection = Inspection(defect=0.06, detection=0.95)
```

## `AGV`

```python
AGV(name: 'str', position: 'tuple[float, float]', width: 'float' = 3, depth: 'float' = 5, speed: 'float' = 6, home_position: 'tuple[float, float] | None' = None, return_to_home_after: 'float | None' = None, capacity: 'int' = 1, dwell_time: 'float' = 0.0, *, operating_mode: 'str' = 'automatic', operator: 'Worker | None' = None, loading_worker: 'Worker | None' = None, unloading_worker: 'Worker | None' = None, operator_skill: 'str | None' = None, load_time: 'float' = 0, unload_time: 'float' = 0) -> None
```

Autonomous guided vehicle.

**Example**

```python
agv = AGV("AGV 1", position=(5, 5), speed=6.0)
```

### `AGV.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = aGV.center
```

### `AGV.path(self, plant, start, end, blocked)`

*Method.* Return waypoints and feet. blocked(path) checks current traffic.

**Example**

```python
points, feet = aGV.path(plant, (2, 2), (6, 2), lambda path: False)
```

### `AGV.travel_seconds(self, distance, loaded)`

*Method.* Override for application-specific motion.

**Example**

```python
seconds = aGV.travel_seconds(20, loaded=True)
```

### `AGV.validate_stop(self, point)`

*Method.* Check a pickup or drop-off center against this carrier's workspace.

**Example**

```python
aGV.validate_stop(aGV.center)
```

## `AMR`

```python
AMR(name: 'str', position: 'tuple[float, float]', width: 'float' = 3, depth: 'float' = 5, speed: 'float' = 6, home_position: 'tuple[float, float] | None' = None, return_to_home_after: 'float | None' = None, capacity: 'int' = 1, dwell_time: 'float' = 0.0, *, operating_mode: 'str' = 'automatic', operator: 'Worker | None' = None, loading_worker: 'Worker | None' = None, unloading_worker: 'Worker | None' = None, operator_skill: 'str | None' = None, load_time: 'float' = 0, unload_time: 'float' = 0) -> None
```

Choose the free Manhattan elbow when the default turn is occupied.

**Example**

```python
amr = AMR("Outbound", (5, 5), speed=5)
```

### `AMR.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = aMR.center
```

### `AMR.path(self, plant, start, end, blocked)`

*Method.* Return waypoints and feet. blocked(path) checks current traffic.

**Example**

```python
points, feet = aMR.path(plant, (2, 2), (6, 2), lambda path: False)
```

### `AMR.travel_seconds(self, distance, loaded)`

*Method.* Override for application-specific motion.

**Example**

```python
seconds = aMR.travel_seconds(20, loaded=True)
```

### `AMR.validate_stop(self, point)`

*Method.* Check a pickup or drop-off center against this carrier's workspace.

**Example**

```python
aMR.validate_stop(aMR.center)
```

## `ASRS`

```python
ASRS(name: 'str', position: 'tuple[float, float]', width: 'float', depth: 'float', capacity: int = 24, store_time: float = 12, retrieve_time: float = 10) -> None
```

Finite automated store with one shared putaway/retrieval shuttle.

**Example**

```python
rack = ASRS("Rack", (20, 10), 8, 8, capacity=12)
```

### `ASRS.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = aSRS.center
```

## `Chute`

```python
Chute(name: 'str', position: 'tuple[float, float]', width: 'float', depth: 'float', speed: float = 6, length: 'float | None' = None, capacity: int = 1, accumulating: bool = False, failure_profile: 'FailureProfile | None' = None) -> None
```

Single-file gravity slide at an effective average speed.

**Example**

```python
slide = Chute("Slide", (20, 10), 12, 4)
```

### `Chute.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = chute.center
```

### `Chute.effective_length`

*Property.* Belt length in feet (defaults to ``max(width, depth)``).

**Example**

```python
value = chute.effective_length
```

### `Chute.transit_time`

*Property.* Unimpeded transit time across the belt in seconds.

**Example**

```python
value = chute.transit_time
```

## `GravityRoller`

```python
GravityRoller(name: 'str', position: 'tuple[float, float]', width: 'float', depth: 'float', speed: float = 1.5, length: 'float | None' = None, capacity: 'int | None' = None, accumulating: 'bool' = True, failure_profile: 'FailureProfile | None' = None) -> None
```

Gravity rollers at an effective average speed.

**Example**

```python
rollers = GravityRoller("Rollers", (20, 10), 12, 4, capacity=4)
```

### `GravityRoller.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = gravityRoller.center
```

### `GravityRoller.effective_length`

*Property.* Belt length in feet (defaults to ``max(width, depth)``).

**Example**

```python
value = gravityRoller.effective_length
```

### `GravityRoller.transit_time`

*Property.* Unimpeded transit time across the belt in seconds.

**Example**

```python
value = gravityRoller.transit_time
```

## `VerticalLift`

```python
VerticalLift(name: 'str', position: 'tuple[float, float]', width: 'float', depth: 'float', speed: float = 3, length: float = 12, capacity: int = 1, accumulating: 'bool' = True, failure_profile: 'FailureProfile | None' = None, *, operating_mode: 'str' = 'automatic', operator: 'Worker | None' = None, loading_worker: 'Worker | None' = None, unloading_worker: 'Worker | None' = None, operator_skill: 'str | None' = None, load_time: float = 0, unload_time: float = 0) -> None
```

Single platform. Length is the vertical rise. Return empty before the next load.

**Example**

```python
lift = VerticalLift("Lift", (20, 10), 6, 6, length=15)
```

### `VerticalLift.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = verticalLift.center
```

### `VerticalLift.effective_length`

*Property.* Belt length in feet (defaults to ``max(width, depth)``).

**Example**

```python
value = verticalLift.effective_length
```

### `VerticalLift.transit_time`

*Property.* Unimpeded transit time across the belt in seconds.

**Example**

```python
value = verticalLift.transit_time
```

## `ElectricPalletTruck`

```python
ElectricPalletTruck(name: 'str', position: 'tuple[float, float]', width: float = 2.5, depth: float = 5, speed: float = 5, home_position: 'tuple[float, float] | None' = None, return_to_home_after: 'float | None' = None, capacity: 'int' = 1, dwell_time: 'float' = 0.0, load_time: float = 4, unload_time: float = 3, *, operating_mode: 'str' = 'manual', operator: 'Worker | None' = None, loading_worker: 'Worker | None' = None, unloading_worker: 'Worker | None' = None, operator_skill: 'str | None' = None) -> None
```

Battery-powered pallet truck with an operator.

**Example**

```python
truck = ElectricPalletTruck("Truck", (5, 5))
```

### `ElectricPalletTruck.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = electricPalletTruck.center
```

### `ElectricPalletTruck.path(self, plant, start, end, blocked)`

*Method.* Return waypoints and feet. blocked(path) checks current traffic.

**Example**

```python
points, feet = electricPalletTruck.path(plant, (2, 2), (6, 2), lambda path: False)
```

### `ElectricPalletTruck.travel_seconds(self, distance, loaded)`

*Method.* Override for application-specific motion.

**Example**

```python
seconds = electricPalletTruck.travel_seconds(20, loaded=True)
```

### `ElectricPalletTruck.validate_stop(self, point)`

*Method.* Check a pickup or drop-off center against this carrier's workspace.

**Example**

```python
electricPalletTruck.validate_stop(electricPalletTruck.center)
```

## `HandCart`

```python
HandCart(name: 'str', position: 'tuple[float, float]', width: float = 2, depth: float = 3, speed: float = 3, home_position: 'tuple[float, float] | None' = None, return_to_home_after: 'float | None' = None, capacity: int = 4, dwell_time: 'float' = 0.0, load_time: float = 2, unload_time: float = 2, *, operating_mode: 'str' = 'manual', operator: 'Worker | None' = None, loading_worker: 'Worker | None' = None, unloading_worker: 'Worker | None' = None, operator_skill: 'str | None' = None) -> None
```

Small operator-pushed cart.

**Example**

```python
cart = HandCart("Cart", (5, 5), capacity=3)
```

### `HandCart.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = handCart.center
```

### `HandCart.path(self, plant, start, end, blocked)`

*Method.* Return waypoints and feet. blocked(path) checks current traffic.

**Example**

```python
points, feet = handCart.path(plant, (2, 2), (6, 2), lambda path: False)
```

### `HandCart.travel_seconds(self, distance, loaded)`

*Method.* Override for application-specific motion.

**Example**

```python
seconds = handCart.travel_seconds(20, loaded=True)
```

### `HandCart.validate_stop(self, point)`

*Method.* Check a pickup or drop-off center against this carrier's workspace.

**Example**

```python
handCart.validate_stop(handCart.center)
```

## `OverheadCrane`

```python
OverheadCrane(name: 'str', position: 'tuple[float, float]', width: 'float' = 3, depth: 'float' = 5, speed: float = 3, home_position: 'tuple[float, float] | None' = None, return_to_home_after: 'float | None' = None, capacity: 'int' = 1, dwell_time: 'float' = 0.0, load_time: float = 15, unload_time: float = 15, *, operating_mode: str = 'manual', operator: 'Worker | None' = None, loading_worker: 'Worker | None' = None, unloading_worker: 'Worker | None' = None, operator_skill: 'str | None' = None) -> None
```

Bridge and trolley move sequentially. Include hoisting in handling times.

**Example**

```python
crane = OverheadCrane("Bridge", (5, 5), operator=Worker("Sam", (3, 3)))
```

### `OverheadCrane.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = overheadCrane.center
```

### `OverheadCrane.path(self, plant, start, end, blocked)`

*Method.* Return waypoints and feet. blocked(path) checks current traffic.

**Example**

```python
points, feet = overheadCrane.path(plant, (2, 2), (6, 2), lambda path: False)
```

### `OverheadCrane.travel_seconds(self, distance, loaded)`

*Method.* Override for application-specific motion.

**Example**

```python
seconds = overheadCrane.travel_seconds(20, loaded=True)
```

### `OverheadCrane.validate_stop(self, point)`

*Method.* Check a pickup or drop-off center against this carrier's workspace.

**Example**

```python
overheadCrane.validate_stop(overheadCrane.center)
```

## `PalletJack`

```python
PalletJack(name: 'str', position: 'tuple[float, float]', width: float = 2.5, depth: float = 5, speed: float = 3, home_position: 'tuple[float, float] | None' = None, return_to_home_after: 'float | None' = None, capacity: 'int' = 1, dwell_time: 'float' = 0.0, load_time: float = 8, unload_time: float = 6, *, operating_mode: 'str' = 'manual', operator: 'Worker | None' = None, loading_worker: 'Worker | None' = None, unloading_worker: 'Worker | None' = None, operator_skill: 'str | None' = None) -> None
```

Walk-behind manual jack.

**Example**

```python
jack = PalletJack("Jack", (5, 5))
```

### `PalletJack.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = palletJack.center
```

### `PalletJack.path(self, plant, start, end, blocked)`

*Method.* Return waypoints and feet. blocked(path) checks current traffic.

**Example**

```python
points, feet = palletJack.path(plant, (2, 2), (6, 2), lambda path: False)
```

### `PalletJack.travel_seconds(self, distance, loaded)`

*Method.* Override for application-specific motion.

**Example**

```python
seconds = palletJack.travel_seconds(20, loaded=True)
```

### `PalletJack.validate_stop(self, point)`

*Method.* Check a pickup or drop-off center against this carrier's workspace.

**Example**

```python
palletJack.validate_stop(palletJack.center)
```

## `RailGuidedVehicle`

```python
RailGuidedVehicle(name: 'str', position: 'tuple[float, float]', width: 'float' = 3, depth: 'float' = 5, speed: 'float' = 6, home_position: 'tuple[float, float] | None' = None, return_to_home_after: 'float | None' = None, capacity: 'int' = 1, dwell_time: 'float' = 0.0, axis: str = 'x', *, operating_mode: 'str' = 'automatic', operator: 'Worker | None' = None, loading_worker: 'Worker | None' = None, unloading_worker: 'Worker | None' = None, operator_skill: 'str | None' = None, load_time: 'float' = 0, unload_time: 'float' = 0) -> None
```

Powered rail along the x or y axis through the vehicle's initial center.

**Example**

```python
rail = RailGuidedVehicle("Rail", (5, 5), axis="y")
```

### `RailGuidedVehicle.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = railGuidedVehicle.center
```

### `RailGuidedVehicle.path(self, plant, start, end, blocked)`

*Method.* Return waypoints and feet. blocked(path) checks current traffic.

**Example**

```python
points, feet = railGuidedVehicle.path(plant, (2, 2), (6, 2), lambda path: False)
```

### `RailGuidedVehicle.travel_seconds(self, distance, loaded)`

*Method.* Override for application-specific motion.

**Example**

```python
seconds = railGuidedVehicle.travel_seconds(20, loaded=True)
```

### `RailGuidedVehicle.validate_stop(self, point)`

*Method.* Check a pickup or drop-off center against this carrier's workspace.

**Example**

```python
railGuidedVehicle.validate_stop(railGuidedVehicle.center)
```

## `RobotArm`

```python
RobotArm(name: 'str', position: 'tuple[float, float]', width: float = 2, depth: float = 2, speed: 'float' = 6, home_position: 'tuple[float, float] | None' = None, return_to_home_after: 'float | None' = None, capacity: 'int' = 1, dwell_time: 'float' = 0.0, load_time: float = 1, unload_time: float = 1, reach: float = 10, *, operating_mode: 'str' = 'automatic', operator: 'Worker | None' = None, loading_worker: 'Worker | None' = None, unloading_worker: 'Worker | None' = None, operator_skill: 'str | None' = None) -> None
```

Fixed base with a moving gripper and circular reach.

**Example**

```python
arm = RobotArm("Arm", (5, 5), reach=12)
```

### `RobotArm.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = robotArm.center
```

### `RobotArm.path(self, plant, start, end, blocked)`

*Method.* Return waypoints and feet. blocked(path) checks current traffic.

**Example**

```python
points, feet = robotArm.path(plant, (2, 2), (6, 2), lambda path: False)
```

### `RobotArm.travel_seconds(self, distance, loaded)`

*Method.* Override for application-specific motion.

**Example**

```python
seconds = robotArm.travel_seconds(20, loaded=True)
```

### `RobotArm.validate_stop(self, point)`

*Method.* Check a pickup or drop-off center against this carrier's workspace.

**Example**

```python
robotArm.validate_stop(robotArm.center)
```

## `TuggerTrain`

```python
TuggerTrain(name: 'str', position: 'tuple[float, float]', width: 'float' = 4, depth: 'float' = 8, speed: float = 6, home_position: 'tuple[float, float] | None' = None, return_to_home_after: 'float | None' = None, capacity: int = 6, dwell_time: float = 20, load_time: float = 5, unload_time: float = 5, *, operating_mode: 'str' = 'manual', operator: 'Worker | None' = None, loading_worker: 'Worker | None' = None, unloading_worker: 'Worker | None' = None, operator_skill: 'str | None' = None) -> None
```

Consolidate multiple drop-offs from one origin in request order.

**Example**

```python
train = TuggerTrain("Train", (5, 5), capacity=4)
```

### `TuggerTrain.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = tuggerTrain.center
```

### `TuggerTrain.path(self, plant, start, end, blocked)`

*Method.* Return waypoints and feet. blocked(path) checks current traffic.

**Example**

```python
points, feet = tuggerTrain.path(plant, (2, 2), (6, 2), lambda path: False)
```

### `TuggerTrain.travel_seconds(self, distance, loaded)`

*Method.* Override for application-specific motion.

**Example**

```python
seconds = tuggerTrain.travel_seconds(20, loaded=True)
```

### `TuggerTrain.validate_stop(self, point)`

*Method.* Check a pickup or drop-off center against this carrier's workspace.

**Example**

```python
tuggerTrain.validate_stop(tuggerTrain.center)
```

## `Buffer`

```python
Buffer(name: 'str', position: 'tuple[float, float]', width: 'float', depth: 'float', capacity: 'int | None' = None) -> None
```

Intentional intermediate storage; ``capacity=None`` means unlimited.

**Example**

```python
buffer = Buffer("WIP", position=(30, 10), width=8, depth=8, capacity=20)
```

### `Buffer.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = buffer.center
```

## `ChoiceParam`

```python
ChoiceParam(name: 'str', choices: 'tuple[Any, ...]', apply: 'Callable[[Plant, Any], None] | None' = None) -> None
```

Discrete categorical decision variable.

**Example**

```python
param = ChoiceParam("AGV Fleet.dispatch_rule", ["nearest_idle", "round_robin"])
```

### `ChoiceParam.mutate(self, value: 'Any', rng: 'np.random.Generator') -> 'Any'`

*Method.* No public description is available.

**Example**

```python
value = choiceParam.mutate()
```

### `ChoiceParam.sample(self, rng: 'np.random.Generator') -> 'Any'`

*Method.* No public description is available.

**Example**

```python
value = choiceParam.sample()
```

## `Combiner`

```python
Combiner(name: 'str', position: 'tuple[float, float]', width: 'float', depth: 'float', processing_time: 'Distribution | float | None' = None, processing_times: 'Mapping[str, Distribution | float] | None' = None, worker: 'Worker | Sequence[Worker] | ResourcePool | None' = None, required_skill: 'str | None' = None, capacity: 'int' = 1, setup_times: 'Mapping[tuple[str, str], Distribution | float] | None' = None, setup_worker: 'Worker | None' = None, failure_profile: 'FailureProfile | None' = None, shift_schedule: 'ShiftSchedule | None' = None, queue_discipline: 'str' = 'FIFO', recipe: 'Mapping[Any, int]' = <factory>, output_product: 'Any' = None, *, cycle: 'MachineCycle' = <factory>, equipment: 'Settings | None' = None, processing_rule: 'ProcessingTimeRule | None' = None) -> None
```

An assembly/kitting station that combines required input Parts into one output Product.

**Example**

```python
combiner = Combiner("Assembly", position=(50, 10), width=10, depth=8, processing_time=90, batch_size=2)
```

### `Combiner.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = combiner.center
```

### `Combiner.setup_time_for(self, prev_product: 'str | None', next_product: 'str') -> 'Distribution | None'`

*Method.* Return the changeover distribution when switching from ``prev_product`` to ``next_product``.

**Example**

```python
value = combiner.setup_time_for()
```

### `Combiner.time_for(self, product_name: 'str') -> 'Distribution'`

*Method.* Return the processing-time distribution for a Product name.

**Example**

```python
value = combiner.time_for()
```

### `Combiner.workers`

*Property.* Return assigned operators as a list (empty when a ResourcePool is used).

**Example**

```python
value = combiner.workers
```

## `ConditionalRoute`

```python
ConditionalRoute(attribute: 'str', cases: 'Mapping[Any, PhysicalComponent]', default: 'PhysicalComponent', continuations: 'Mapping[PhysicalComponent, PhysicalComponent] | None' = None) -> None
```

Choose a destination from a Part or Product attribute without callbacks.

Example: ``ConditionalRoute("grade", {"A": premium}, default=standard)``
reads ``Product(attributes={"grade": "A"})`` for each generated Part.

**Example**

```python
decision = ConditionalRoute("grade", {"A": premium}, default=standard)
```

### `ConditionalRoute.choose(self, part: 'Part', rng: 'np.random.Generator') -> 'PhysicalComponent'`

*Method.* Choose the next component, or ``None`` to scrap the Part.

**Example**

```python
destination = decision.choose(part, rng)
```

### `ConditionalRoute.destinations(self) -> 'list[PhysicalComponent]'`

*Method.* Return all physical destinations possible during validation.

**Example**

```python
value = decision.destinations()
```

## `Connection`

```python
Connection(origin: 'PhysicalComponent', destination: 'PhysicalComponent', worker: 'Worker | None' = None, transporter: 'Forklift | AGV | None' = None, name: 'str | None' = None, pool: 'Any' = None, direct: 'bool' = False) -> None
```

The assigned movement resources between two physical locations.

**Example**

```python
connection = plant.connect(source, machine, worker=worker)
```

## `Constant`

```python
Constant(value: 'float') -> None
```

A deterministic value, such as ``Constant(60)`` seconds.

**Example**

```python
distribution = Constant(60)
```

### `Constant.sample(self, rng: 'np.random.Generator') -> 'float'`

*Method.* Return one nonnegative sample.

**Example**

```python
value = distribution.sample()
```

### `Constant.to_config(self) -> 'dict[str, Any]'`

*Method.* Return a JSON-serializable description.

**Example**

```python
value = distribution.to_config()
```

## `Conveyor`

```python
Conveyor(name: 'str', position: 'tuple[float, float]', width: 'float', depth: 'float', speed: 'float' = 2.0, length: 'float | None' = None, capacity: 'int | None' = None, accumulating: 'bool' = True, failure_profile: 'FailureProfile | None' = None) -> None
```

A powered conveyor belt with transit time, optional capacity, and accumulation behavior.

**Example**

```python
conveyor = Conveyor("Belt 1", position=(20, 10), width=12, depth=4, speed=2.0, capacity=6)
```

### `Conveyor.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = conveyor.center
```

### `Conveyor.effective_length`

*Property.* Belt length in feet (defaults to ``max(width, depth)``).

**Example**

```python
value = conveyor.effective_length
```

### `Conveyor.transit_time`

*Property.* Unimpeded transit time across the belt in seconds.

**Example**

```python
value = conveyor.transit_time
```

## `Distribution`

```python
Distribution()
```

Base class for a time distribution.

Call :meth:`sample` with a NumPy generator to obtain one value in seconds.

**Example**

```python
distribution = Constant(60)  # Concrete Distribution
```

### `Distribution.sample(self, rng: 'np.random.Generator') -> 'float'`

*Method.* Return one nonnegative sample.

**Example**

```python
seconds = distribution.sample(rng)
```

### `Distribution.to_config(self) -> 'dict[str, Any]'`

*Method.* Return a JSON-serializable description.

**Example**

```python
value = distribution.to_config()
```

## `DistributionError`

```python
DistributionError
```

Raised when a probability distribution has invalid parameters.

**Example**

```python
try:
    plant.validate()
except DistributionError as error:
    print(error)
```

## `DynamicRoute`

```python
DynamicRoute(candidates: 'Sequence[PhysicalComponent]', policy: 'Any' = None, continuations: 'Mapping[PhysicalComponent, PhysicalComponent] | None' = None, name: 'str' = 'DynamicRoute') -> None
```

Policy-driven or RL-controlled routing decision across candidate destinations.

If ``policy`` is provided, calls ``policy.select_action(obs, candidates, context)``.
If ``policy`` is ``None`` and run inside :class:`PlantEnv` (``mode="event"``),
pauses the engine at the decision epoch so an external RL agent chooses the branch.

**Example**

```python
decision = DynamicRoute([machine_a, machine_b], policy=my_policy)
```

### `DynamicRoute.choose(self, part: 'Part', rng: 'np.random.Generator') -> 'PhysicalComponent'`

*Method.* Choose the next component, or ``None`` to scrap the Part.

**Example**

```python
value = dynamicRoute.choose()
```

### `DynamicRoute.destinations(self) -> 'list[PhysicalComponent]'`

*Method.* Return all physical destinations possible during validation.

**Example**

```python
value = dynamicRoute.destinations()
```

## `Experiment`

```python
Experiment(base_plant: 'Plant', factors: 'Mapping[str, Sequence[Any]]', *, replications: 'int' = 3, duration: 'float' = 3600.0, warm_up: 'float' = 0.0, seed: 'int | None' = 42, sampling: 'str' = 'grid', n_samples: 'int | None' = None, metrics: 'Sequence[str] | None' = None, appliers: 'Mapping[str, Callable[[Plant, Any], None]] | None' = None, max_workers: 'int | None' = 1) -> 'None'
```

Parallel parameter-sweep runner supporting full factorial grid and Latin Hypercube Sampling.

**Example**

```python
exp = Experiment(plant, {"Cutting.capacity": [1, 2]}, replications=3, duration=3600, seed=42)
```

### `Experiment.run(self) -> 'ExperimentResult'`

*Method.* Execute all scenarios and return an :class:`ExperimentResult`.

**Example**

```python
value = experiment.run()
```

## `ExperimentResult`

```python
ExperimentResult(dataframe: 'pd.DataFrame', factors: 'list[str]', metrics: 'tuple[str, ...]') -> 'None'
```

Structured results from a multi-scenario :class:`Experiment` sweep.

**Example**

```python
exp_result = exp.run()
```

### `ExperimentResult.best(self, metric: 'str', direction: 'str' = 'maximize') -> 'pd.Series'`

*Method.* Return the best scenario row for ``metric``.

**Example**

```python
value = experimentResult.best()
```

### `ExperimentResult.export_csv(self, path: 'str | Path' = 'outputs/csv/experiment.csv') -> 'Path'`

*Method.* No public description is available.

**Example**

```python
value = experimentResult.export_csv()
```

## `Exponential`

```python
Exponential(mean: 'float') -> None
```

An exponential distribution parameterized by its mean.

**Example**

```python
distribution = Exponential(mean=60)
```

### `Exponential.sample(self, rng: 'np.random.Generator') -> 'float'`

*Method.* Return one nonnegative sample.

**Example**

```python
value = distribution.sample()
```

### `Exponential.to_config(self) -> 'dict[str, Any]'`

*Method.* Return a JSON-serializable description.

**Example**

```python
value = distribution.to_config()
```

## `FailureProfile`

```python
FailureProfile(mtbf: 'Distribution | float', mttr: 'Distribution | float', mode: 'str' = 'busy_time', preempt: 'bool' = True, repair_worker: 'Any' = None, required_skill: 'str | None' = None) -> None
```

Machine or Conveyor breakdown and maintenance profile.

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

**Example**

```python
failures = FailureProfile(mtbf=Exponential(1800), mttr=Uniform(120, 240), mode="busy_time")
```

## `FloatParam`

```python
FloatParam(name: 'str', low: 'float', high: 'float', apply: 'Callable[[Plant, float], None] | None' = None) -> None
```

Continuous decision variable in ``[low, high]``.

**Example**

```python
param = FloatParam("AGV 1.speed", low=3.0, high=10.0)
```

### `FloatParam.mutate(self, value: 'float', rng: 'np.random.Generator') -> 'float'`

*Method.* No public description is available.

**Example**

```python
value = floatParam.mutate()
```

### `FloatParam.sample(self, rng: 'np.random.Generator') -> 'float'`

*Method.* No public description is available.

**Example**

```python
value = floatParam.sample()
```

## `Forklift`

```python
Forklift(name: 'str', position: 'tuple[float, float]', width: 'float' = 4, depth: 'float' = 8, speed: 'float' = 8, home_position: 'tuple[float, float] | None' = None, return_to_home_after: 'float | None' = None, capacity: 'int' = 1, dwell_time: 'float' = 0.0, *, operating_mode: 'str' = 'manual', operator: 'Worker | None' = None, loading_worker: 'Worker | None' = None, unloading_worker: 'Worker | None' = None, operator_skill: 'str | None' = None, load_time: 'float' = 0, unload_time: 'float' = 0) -> None
```

Driver-operated equipment.

**Example**

```python
forklift = Forklift("Forklift 1", position=(5, 5))
```

### `Forklift.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = forklift.center
```

### `Forklift.path(self, plant, start, end, blocked)`

*Method.* Return waypoints and feet. blocked(path) checks current traffic.

**Example**

```python
points, feet = forklift.path(plant, (2, 2), (6, 2), lambda path: False)
```

### `Forklift.travel_seconds(self, distance, loaded)`

*Method.* Override for application-specific motion.

**Example**

```python
seconds = forklift.travel_seconds(20, loaded=True)
```

### `Forklift.validate_stop(self, point)`

*Method.* Check a pickup or drop-off center against this carrier's workspace.

**Example**

```python
forklift.validate_stop(forklift.center)
```

## `IntParam`

```python
IntParam(name: 'str', low: 'int', high: 'int', apply: 'Callable[[Plant, int], None] | None' = None) -> None
```

Integer decision variable in ``[low, high]`` inclusive.

**Example**

```python
param = IntParam("Cutting.capacity", low=1, high=4)
```

### `IntParam.mutate(self, value: 'int', rng: 'np.random.Generator') -> 'int'`

*Method.* No public description is available.

**Example**

```python
value = intParam.mutate()
```

### `IntParam.sample(self, rng: 'np.random.Generator') -> 'int'`

*Method.* No public description is available.

**Example**

```python
value = intParam.sample()
```

## `KanbanLoop`

```python
KanbanLoop(upstream: 'Any', downstream: 'Any', cards: 'int', name: 'str' = '') -> None
```

Pull-control Kanban card loop between an ``upstream`` and ``downstream`` component.

**Example**

```python
kanban = KanbanLoop(upstream=mach_a, downstream=mach_b, cards=4)
```

## `LayoutError`

```python
LayoutError
```

Raised when a component is outside the plant or violates clearance.

**Example**

```python
try:
    plant.validate()
except LayoutError as error:
    print(error)
```

## `Machine`

```python
Machine(name: 'str', position: 'tuple[float, float]', width: 'float', depth: 'float', processing_time: 'Distribution | float | None' = None, processing_times: 'Mapping[str, Distribution | float] | None' = None, worker: 'Worker | Sequence[Worker] | ResourcePool | None' = None, required_skill: 'str | None' = None, capacity: 'int' = 1, setup_times: 'Mapping[tuple[str, str], Distribution | float] | None' = None, setup_worker: 'Worker | None' = None, failure_profile: 'FailureProfile | None' = None, shift_schedule: 'ShiftSchedule | None' = None, queue_discipline: 'str' = 'FIFO', *, cycle: 'MachineCycle' = <factory>, equipment: 'Settings | None' = None, processing_rule: 'ProcessingTimeRule | None' = None) -> None
```

A processing resource with an automatically managed input queue.

**Example**

```python
machine = Machine("Cutting", (30, 10), 10, 8, processing_time=60)
```

### `Machine.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = machine.center
```

### `Machine.setup_time_for(self, prev_product: 'str | None', next_product: 'str') -> 'Distribution | None'`

*Method.* Return the changeover distribution when switching from ``prev_product`` to ``next_product``.

**Example**

```python
value = machine.setup_time_for()
```

### `Machine.time_for(self, product_name: 'str') -> 'Distribution'`

*Method.* Return the processing-time distribution for a Product name.

**Example**

```python
distribution = machine.time_for("Product A")
```

### `Machine.workers`

*Property.* Return assigned operators as a list (empty when a ResourcePool is used).

**Example**

```python
value = machine.workers
```

## `MachineCycle`

```python
MachineCycle(load_time: float = 0, unload_time: float = 0, clean_time: float = 0, clean_every: int = 1, unattended: bool = False, loader: str = '', unloader: str = '', cleaner: str = '', technician: str = '', fixture: str = '', consumable: str = '', units_per_cycle: int = 1, machine_paced: bool = False) -> None
```

Optional tasks per slot. Worker and pool references use plant names.

**Example**

```python
tasks = MachineCycle(load_time=2, unload_time=1, unattended=True)
```

## `CNC`

```python
CNC(cuts: str = '', magazine: int = 8, tool_life: int = 0, tool_change: float = 0, replacement_time: float = 0) -> None
```

Comma-separated tool:seconds cuts after the base cycle. Tool life counts uses.

**Example**

```python
profile = CNC(cuts="drill:8,finish:6", tool_life=100)
```

### `CNC.operations(self)`

*Method.* No public description is available.

**Example**

```python
value = cNC.operations()
```

## `Lathe`

```python
Lathe(cuts: str = '', magazine: int = 8, tool_life: int = 0, tool_change: float = 0, replacement_time: float = 0, revolutions: float = 0, rpm: float = 600) -> None
```

Turning time adds revolutions divided by spindle RPM.

**Example**

```python
profile = Lathe(revolutions=300, rpm=600)
```

### `Lathe.operations(self)`

*Method.* No public description is available.

**Example**

```python
value = lathe.operations()
```

## `Mill`

```python
Mill(cuts: str = '', magazine: int = 8, tool_life: int = 0, tool_change: float = 0, replacement_time: float = 0, path_length: float = 0, feed: float = 1) -> None
```

Milling time adds tool path length divided by feed in feet per minute.

**Example**

```python
profile = Mill(path_length=2, feed=6)
```

### `Mill.operations(self)`

*Method.* No public description is available.

**Example**

```python
value = mill.operations()
```

## `Press`

```python
Press(strokes: int = 1, strokes_per_minute: float = 60, die_change: float = 0) -> None
```

Stroke count and product-dependent die change.

**Example**

```python
profile = Press(strokes=3, strokes_per_minute=60, die_change=45)
```

## `InjectionMolder`

```python
InjectionMolder(cavities: int = 1, cooling_time: float = 0) -> None
```

One shot yields a unit from each cavity after cooling.

**Example**

```python
profile = InjectionMolder(cavities=3, cooling_time=8)
```

## `Furnace`

```python
Furnace(batch_min: int = 1, batch_max: int = 1, heating_time: float = 0, cooling_time: float = 0) -> None
```

Batch heating, base soak time and cooling.

**Example**

```python
profile = Furnace(batch_min=2, batch_max=6, heating_time=60)
```

## `RobotCell`

```python
RobotCell(robot: str = '', reach: float = 6, pick_distance: float = 0, place_distance: float = 0, pick_time: float = 0, place_time: float = 0) -> None
```

Shared robot working within a radial reach from the station center.

**Example**

```python
profile = RobotCell(robot="Arm", pick_time=1, place_time=2)
```

## `Welder`

```python
Welder(seam_length: float = 0, weld_speed: float = 1) -> None
```

Add arc time for a seam. Set fixture and consumable on MachineCycle.

**Example**

```python
profile = Welder(seam_length=2, weld_speed=4)
```

## `Gauge`

```python
Gauge(dimension: str = 'dimension', nominal: float = 0, tolerance: float = 0, deviation: float = 0, bias: float = 0, drift: float = 0, calibrate_every: int = 0, calibration_time: float = 0) -> None
```

Measure a numeric part attribute with normal error and per-cycle drift.

**Example**

```python
profile = Gauge(nominal=20, tolerance=.05, drift=.01)
```

## `Packer`

```python
Packer(pack_size: int = 1) -> None
```

Group same-product units in complete packages, preserving individual identity.

**Example**

```python
profile = Packer(pack_size=4)
```

## `Palletizer`

```python
Palletizer(rows: int = 1, columns: int = 1, layers: int = 1, layer_time: float = 0) -> None
```

One pallet cycle groups a complete stack of rectangular layers.

**Example**

```python
profile = Palletizer(rows=2, columns=3, layers=4)
```

## `Printer3D`

```python
Printer3D(tray_size: int = 1, material_per_part: int = 1, deposition_rate: float = 1) -> None
```

A build tray uses material units per part and deposits at a fixed rate.

**Example**

```python
profile = Printer3D(tray_size=4, material_per_part=2, deposition_rate=6)
```

## `ManualStation`

```python
ManualStation(learning: float = 0, minimum_factor: float = 0.7, fatigue_per_hour: float = 0, ergonomic_factor: float = 1, rest_after: float = 0, rest_time: float = 0) -> None
```

Per-worker learning, fatigue and mandatory recovery after a work interval.

**Example**

```python
profile = ManualStation(learning=.1, fatigue_per_hour=.04)
```

## `ManufacturingSimError`

```python
ManufacturingSimError
```

Base class for all framework errors.

**Example**

```python
try:
    plant.validate()
except ManufacturingSimError as error:
    print(error)
```

## `NavGraph`

```python
NavGraph(plant: 'Any', *, margin: 'float' = 0.5) -> 'None'
```

Obstacle-aware floorplan navigation graph with cached A* shortest paths.

Builds visibility waypoints around all stationary footprints (expanded by
``margin`` feet) plus any user-defined ``plant.aisles`` segments.

**Example**

```python
nav = NavGraph(plant)
```

### `NavGraph.shortest_path(self, origin: 'Point', destination: 'Point') -> 'tuple[list[Point], float]'`

*Method.* Return ``(waypoints, total_distance)`` avoiding all stationary footprints.

**Example**

```python
value = navGraph.shortest_path()
```

## `Normal`

```python
Normal(mean: 'float', std: 'float') -> None
```

A normal distribution that resamples, rather than clamps, negatives.

**Example**

```python
distribution = Normal(mean=60, std=8)
```

### `Normal.sample(self, rng: 'np.random.Generator') -> 'float'`

*Method.* Return one nonnegative sample.

**Example**

```python
value = distribution.sample()
```

### `Normal.to_config(self) -> 'dict[str, Any]'`

*Method.* Return a JSON-serializable description.

**Example**

```python
value = distribution.to_config()
```

## `ObservationBuilder`

```python
ObservationBuilder(plant: 'Plant', *, mode: 'str' = 'vector', wip_scale: 'float' = 20.0, queue_scale: 'float' = 10.0) -> 'None'
```

Build normalized NumPy vector or GNN-ready graph observations from a live engine.

**Example**

```python
obs_builder = ObservationBuilder(plant, mode="vector")
```

### `ObservationBuilder.build(self, engine: 'SimulationEngine') -> 'np.ndarray | dict[str, np.ndarray]'`

*Method.* Extract current observation from ``engine``.

**Example**

```python
value = observationBuilder.build()
```

### `ObservationBuilder.vector_dim`

*Property.* Length of flat vector observation.

**Example**

```python
value = observationBuilder.vector_dim
```

## `OptimizationResult`

```python
OptimizationResult(best_params: 'dict[str, Any]', best_score: 'float', best_plant: 'Plant', history: 'pd.DataFrame', objective: 'str', direction: 'str') -> None
```

Output of a simulation :class:`Optimizer` run.

**Example**

```python
opt_result = optimizer.run()
```

## `Optimizer`

```python
Optimizer(base_plant: 'Plant', parameters: 'Sequence[IntParam | FloatParam | ChoiceParam]', *, objective: 'str' = 'throughput_scheduled', direction: 'str' = 'maximize', constraints: 'Sequence[tuple[str, str, float]] | None' = None, budget: 'int' = 20, replications: 'int' = 2, duration: 'float' = 3600.0, warm_up: 'float' = 0.0, seed: 'int' = 42) -> 'None'
```

Derivative-free simulation optimizer using evolutionary local search.

**Example**

```python
optimizer = Optimizer(plant, [IntParam("Cutting.capacity", 1, 3)], objective="throughput_scheduled")
```

### `Optimizer.run(self) -> 'OptimizationResult'`

*Method.* Search parameter space within ``budget`` evaluations and return best feasible design.

**Example**

```python
value = optimizer.run()
```

## `Part`

```python
Part(product: 'Product', created_time: 'float', current_location: 'PhysicalComponent', part_id: 'str' = <factory>, travel_distance: 'float' = 0.0, waiting_time: 'float' = 0.0, processing_time: 'float' = 0.0, transport_time: 'float' = 0.0, completion_time: 'float | None' = None, scrapped_time: 'float | None' = None, scrap_reason: 'str | None' = None, history: 'list[dict[str, Any]]' = <factory>, attributes: 'dict[str, Any]' = <factory>, route_index: 'int' = 0, waiting_by_category: 'dict[str, float]' = <factory>, rework_counts: 'dict[str, int]' = <factory>, priority: 'int' = 0, due_time: 'float | None' = None) -> None
```

One simulation entity with a complete event history.

**Example**

```python
part = result.parts[0]
```

### `Part.lead_time`

*Property.* Return creation-to-Sink time for a completed Part.

**Example**

```python
value = part.lead_time
```

### `Part.product_type`

*Property.* Return the Product name for convenient inspection.

**Example**

```python
value = part.product_type
```

### `Part.record(self, timestamp: 'float', event_type: 'str', **details: 'Any') -> 'None'`

*Method.* Append an event to this Part's inspectable history.

**Example**

```python
part.record(120, "inspection", resource="Inspection")
```

### `Part.scrap_system_time`

*Property.* Return creation-to-scrap time, or ``None`` for a nonscrapped Part.

Example: ``part.scrap_system_time`` returns seconds spent in the system
before a terminal quality decision.

**Example**

```python
value = part.scrap_system_time
```

## `Plant`

```python
Plant(name: 'str', width: 'float', height: 'float', distance_method: 'str' = 'manhattan', clearance: 'float' = 6.0, output_dir: 'str | Path' = 'outputs', shift_schedule: 'ShiftSchedule | None' = None, conwip_limit: 'int | None' = None, operations: 'Operations | None' = None, production_plan=None) -> 'None'
```

A physical manufacturing system and its simulation configuration.

Parameters use feet for dimensions and seconds for simulation time. The
default distance is Manhattan and the default clearance is six feet.

**Example**

```python
plant = Plant("Teaching Plant", width=100, height=60)
```

### `Plant.add(self, *objects: 'Any') -> 'Plant'`

*Method.* Add components, Products, ResourcePools, or KanbanLoops and return this Plant.

**Example**

```python
plant.add(source, machine, sink, product)
```

### `Plant.add_aisle(self, start: 'tuple[float, float]', end: 'tuple[float, float]') -> 'Plant'`

*Method.* Add an explicit aisle segment between ``start`` and ``end`` (feet) for spatial routing.

**Example**

```python
value = plant.add_aisle()
```

### `Plant.add_kanban(self, upstream: 'PhysicalComponent', downstream: 'PhysicalComponent', cards: 'int', *, name: 'str' = '') -> 'KanbanLoop'`

*Method.* Register a pull-control Kanban card loop between ``upstream`` and ``downstream``.

**Example**

```python
value = plant.add_kanban()
```

### `Plant.animate(self, **kwargs: 'Any') -> 'Any'`

*Method.* Display and export an MP4 and GIF animation of the latest run.

**Example**

```python
value = plant.animate()
```

### `Plant.connect(self, origin: 'PhysicalComponent', destination: 'PhysicalComponent', *, worker: 'Worker | None' = None, transporter: 'Forklift | AGV | None' = None, pool: 'ResourcePool | None' = None, direct: 'bool' = False, name: 'str | None' = None, replace: 'bool' = True) -> 'Connection'`

*Method.* Assign how material moves from ``origin`` to ``destination``.

When ``replace=True`` (the default), any existing connection with the
same ``(origin, destination)`` pair is replaced so redesign scenarios
do not silently keep stale transport assignments. Set ``direct=True``
for zero-travel adjacent handoffs (e.g., into/out of a Conveyor).

**Example**

```python
plant.connect(source, machine, worker=worker)
```

### `Plant.connection(self, origin: 'PhysicalComponent', destination: 'PhysicalComponent') -> 'Connection | None'`

*Method.* Return the configured directed transport connection, if one exists.

**Example**

```python
connection = plant.connection(source, machine)
```

### `Plant.copy(self) -> 'Plant'`

*Method.* Return an independent scenario copy without transient run state.

**Example**

```python
value = plant.copy()
```

### `Plant.distance(self, a: 'PhysicalComponent | tuple[float, float]', b: 'PhysicalComponent | tuple[float, float]') -> 'float'`

*Method.* Calculate center-to-center distance using the configured model.

**Example**

```python
feet = plant.distance(source, machine)
```

### `Plant.load_config(path: 'str | Path') -> 'Plant'`

*Method.* Load and validate a Plant saved by :meth:`save_config`.

**Example**

```python
plant = Plant.load_config("outputs/configs/layout.json")
```

### `Plant.move(self, component: 'PhysicalComponent', position: 'tuple[float, float]') -> 'PhysicalComponent'`

*Method.* Move a component and return the corresponding object in this Plant.

A component from the original Plant may be passed to a copied scenario;
its same-name, same-type counterpart is selected automatically.

**Example**

```python
plant.move(machine, position=(40, 20))
```

### `Plant.path(self, a: 'PhysicalComponent | tuple[float, float]', b: 'PhysicalComponent | tuple[float, float]') -> 'tuple[list[tuple[float, float]], float]'`

*Method.* Return ``(waypoints, distance)`` between ``a`` and ``b`` using the configured model.

**Example**

```python
value = plant.path()
```

### `Plant.report(self) -> 'Any'`

*Method.* Print and return the latest run's headline KPI DataFrame.

**Example**

```python
value = plant.report()
```

### `Plant.run(self, duration: 'float' = 28800, *, seed: 'int | None' = None, event_log: 'bool' = False, warm_up: 'float' = 0.0, record_traces: 'bool' = True) -> 'Any'`

*Method.* Run one experiment and drain all WIP after the arrival cutoff.

**Example**

```python
result = plant.run(duration=3600, seed=42)
```

### `Plant.run_replications(self, replications: 'int' = 3, *, duration: 'float' = 28800, seed: 'int | None' = None, event_log: 'bool' = False, warm_up: 'float' = 0.0, record_traces: 'bool' = True) -> 'Any'`

*Method.* Run independent replications with deterministic derived seeds.

**Example**

```python
replications = plant.run_replications(10, seed=42)
```

### `Plant.save_config(self, path: 'str | Path') -> 'Path'`

*Method.* Save the complete reusable Plant configuration as JSON.

**Example**

```python
plant.save_config("outputs/configs/layout.json")
```

### `Plant.validate(self) -> 'str'`

*Method.* Validate layout, routes, assignments, and skills; return a summary.

**Example**

```python
value = plant.validate()
```

### `Plant.visualize(self, product: 'str | Product | None' = None, **kwargs: 'Any') -> 'Any'`

*Method.* Draw the static plant layout and process-routing arrows.

**Example**

```python
value = plant.visualize()
```

## `PlantConfigurationError`

```python
PlantConfigurationError
```

Raised when a plant configuration is incomplete or inconsistent.

**Example**

```python
try:
    plant.validate()
except PlantConfigurationError as error:
    print(error)
```

## `PlantEnv`

```python
PlantEnv(plant: 'Plant', *, duration: 'float' = 3600.0, mode: 'str' = 'event', dt: 'float' = 60.0, obs_mode: 'str' = 'vector', reward_fn: 'RewardFunction | None' = None, action_handler: 'Callable[[SimulationEngine, Any], None] | None' = None, num_actions: 'int | None' = None, record_traces: 'bool' = False, record_transitions: 'bool' = True) -> 'None'
```

Gymnasium-compatible RL environment wrapping :class:`Plant` and :class:`SimulationEngine`.

Supports:
- ``mode="event"``: advances to each external :class:`DynamicRoute` decision epoch.
- ``mode="interval"``: advances by fixed ``dt`` seconds per step (applying an optional
  ``action_handler(engine, action)``).
- Action masking via ``info["action_mask"]``.
- Offline trajectory recording & export (``.npz`` / ``.csv``) and interactive HTML5
  policy rollout rendering via :meth:`render_html`.

**Example**

```python
env = PlantEnv(plant, duration=3600, mode="event", obs_mode="vector", record_traces=True)
```

### `PlantEnv.action_mask(self) -> 'np.ndarray'`

*Method.* Return boolean mask of shape ``(num_actions,)`` marking valid discrete actions.

**Example**

```python
value = plantEnv.action_mask()
```

### `PlantEnv.export_transitions(self, path: 'str | Path') -> 'Path'`

*Method.* Export recorded ``(obs, action, reward, next_obs, done)`` transitions to ``.npz`` or ``.csv``.

**Example**

```python
value = plantEnv.export_transitions()
```

### `PlantEnv.render_html(self, path: 'str | Path' = 'outputs/animations/rl_rollout.html') -> 'Path'`

*Method.* Export the current episode rollout to the interactive Phase 4 HTML5 Canvas viewer.

**Example**

```python
env.render_html("outputs/animations/rollout.html")
```

### `PlantEnv.reset(self, *, seed: 'int | None' = None, options: 'dict[str, Any] | None' = None) -> 'tuple[Any, dict[str, Any]]'`

*Method.* Reset the plant and advance to the first decision epoch (or ``t = 0``).

**Example**

```python
value = plantEnv.reset()
```

### `PlantEnv.step(self, action: 'Any') -> 'tuple[Any, float, bool, bool, dict[str, Any]]'`

*Method.* Apply ``action``, advance simulation, and return ``(obs, reward, terminated, truncated, info)``.

**Example**

```python
value = plantEnv.step()
```

## `Policy`

```python
Policy(*args, **kwargs)
```

Uniform decision-policy protocol shared by heuristics and ML/RL agents.

**Example**

```python
class MyPolicy:
    def select_action(self, obs, valid_actions, context):
        return valid_actions[0]
```

### `Policy.select_action(self, observation: 'Any', valid_actions: 'Sequence[Any]', context: 'dict[str, Any] | None' = None) -> 'Any'`

*Method.* Choose an action from ``valid_actions`` given ``observation`` and ``context``.

**Example**

```python
value = policy.select_action()
```

## `ProbabilisticRoute`

```python
ProbabilisticRoute(probabilities: 'Mapping[PhysicalComponent, float]', continuations: 'Mapping[PhysicalComponent, PhysicalComponent] | None' = None) -> None
```

Choose among destinations using explicit probabilities that sum to one.

**Example**

```python
decision = ProbabilisticRoute({machine_a: 0.5, machine_b: 0.5})
```

### `ProbabilisticRoute.choose(self, part: 'Part', rng: 'np.random.Generator') -> 'PhysicalComponent'`

*Method.* Choose the next component, or ``None`` to scrap the Part.

**Example**

```python
destination = decision.choose(part, rng)
```

### `ProbabilisticRoute.destinations(self) -> 'list[PhysicalComponent]'`

*Method.* Return all physical destinations possible during validation.

**Example**

```python
value = decision.destinations()
```

## `Product`

```python
Product(name: 'str', route: 'list[Any]', attributes: 'Mapping[str, Any]' = <factory>, priority: 'int' = 0, due_time_offset: 'float | None' = None) -> None
```

A product definition containing its process route and Part attributes.

``attributes`` are copied to every generated Part. They provide a
callback-free way to drive :class:`ConditionalRoute` decisions.

Example: ``Product("Priority", [source, decision, sink], {"grade": "A"})``.

**Example**

```python
product = Product("A", [source, machine, sink])
```

## `ReplicationResult`

```python
ReplicationResult(results: 'Sequence[SimulationResult]') -> 'None'
```

Statistics across independent :class:`SimulationResult` runs.

**Example**

```python
replications = plant.run_replications(3, seed=42)
```

### `ReplicationResult.export_csv(self, path: 'str | Path' = 'outputs/csv/replications.csv') -> 'Path'`

*Method.* Export the replication summary to CSV.

**Example**

```python
replications.export_csv("outputs/csv/replications.csv")
```

### `ReplicationResult.plot(self, metric: 'str' = 'units_produced', **kwargs: 'Any') -> 'Any'`

*Method.* Plot a replication mean with its 95% confidence interval.

**Example**

```python
value = replications.plot()
```

### `ReplicationResult.raw`

*Property.* Return one row of headline values per replication.

**Example**

```python
value = replications.raw
```

### `ReplicationResult.summary`

*Property.* Return mean, sample standard deviation, and exact Student-t 95% confidence interval.

**Example**

```python
value = replications.summary
```

### `ReplicationResult.welch_plot(self, metric: 'str' = 'wip', window: 'int' = 5, **kwargs: 'Any') -> 'Any'`

*Method.* Plot Welch's moving average across replications for warm-up selection.

**Example**

```python
value = replications.welch_plot()
```

## `ResourceAssignmentError`

```python
ResourceAssignmentError
```

Raised when a required worker or transporter is missing or invalid.

**Example**

```python
try:
    plant.validate()
except ResourceAssignmentError as error:
    print(error)
```

## `ResourcePool`

```python
ResourcePool(name: 'str', resources: 'list[MobileResource]', dispatch_rule: 'Any' = 'nearest_idle') -> None
```

A managed pool of mobile resources (Workers, AGVs, or Forklifts) with a dispatch rule.

``dispatch_rule`` may be ``"nearest_idle"``, ``"round_robin"``, ``"least_utilized"``,
or a :class:`Policy` object implementing ``select_action(obs, valid_actions, context)``.

**Example**

```python
pool = ResourcePool("AGV Fleet", [agv1, agv2], dispatch_rule="nearest_idle")
```

## `RewardFunction`

```python
RewardFunction(throughput_weight: 'float' = 10.0, wip_weight: 'float' = 0.01, scrap_weight: 'float' = 5.0, custom_fn: 'Callable[[dict[str, Any], dict[str, Any], float], float] | None' = None) -> None
```

Composable incremental reward function for RL training.

**Example**

```python
reward_fn = RewardFunction(throughput_weight=10.0, wip_weight=0.01)
```

### `RewardFunction.compute(self, prev: 'dict[str, Any]', curr: 'dict[str, Any]', dt: 'float') -> 'float'`

*Method.* No public description is available.

**Example**

```python
value = rewardFunction.compute()
```

## `ReworkRoute`

```python
ReworkRoute(target: 'PhysicalComponent', probability: 'float', next_component: 'PhysicalComponent', max_reworks: 'int' = 1, key: 'str | None' = None) -> None
```

Probabilistically revisit ``target`` up to ``max_reworks`` times.

**Example**

```python
decision = ReworkRoute(machine, 0.1, sink, max_reworks=1)
```

### `ReworkRoute.choose(self, part: 'Part', rng: 'np.random.Generator') -> 'PhysicalComponent'`

*Method.* Choose the next component, or ``None`` to scrap the Part.

**Example**

```python
destination = decision.choose(part, rng)
```

### `ReworkRoute.destinations(self) -> 'list[PhysicalComponent]'`

*Method.* Return all physical destinations possible during validation.

**Example**

```python
value = decision.destinations()
```

## `Route`

```python
Route(origin: 'PhysicalComponent', destination: 'PhysicalComponent', label: 'str | None' = None) -> None
```

One connected edge in an alternative Product route declaration.

Example: ``Product("A", [Route(source, machine), Route(machine, sink)])``.

**Example**

```python
product = Product("A", [Route(source, machine), Route(machine, sink)])
```

## `RoutingError`

```python
RoutingError
```

Raised when a product route cannot be transported as configured.

**Example**

```python
try:
    plant.validate()
except RoutingError as error:
    print(error)
```

## `ScenarioComparison`

```python
ScenarioComparison(results: 'Sequence[SimulationResult]', metrics: 'Sequence[str] | None' = None) -> 'None'
```

Structured baseline-relative KPI comparison across scenarios.

**Example**

```python
comparison = compare(baseline, redesign)
```

### `ScenarioComparison.export_csv(self, path: 'str | Path' = 'outputs/csv/scenario_comparison.csv') -> 'Path'`

*Method.* Export the structured comparison table.

**Example**

```python
comparison.export_csv("outputs/csv/comparison.csv")
```

### `ScenarioComparison.export_html(self, path='outputs/animations/comparison.html', **kwargs)`

*Method.* Write a synchronized comparison of the selected scenarios and metrics.

**Example**

```python
comparison.export_html("outputs/animations/comparison.html")
```

### `ScenarioComparison.plot(self, metric: 'str' = 'units_produced', **kwargs: 'Any') -> 'Any'`

*Method.* Plot values for one KPI across all compared scenarios.

**Example**

```python
value = comparison.plot()
```

## `ScrapRoute`

```python
ScrapRoute(probability: 'float', next_component: 'PhysicalComponent', reason: 'str' = 'quality rejection') -> None
```

Scrap with a probability, otherwise continue to ``next_component``.

**Example**

```python
decision = ScrapRoute(0.05, sink, reason="inspection")
```

### `ScrapRoute.choose(self, part: 'Part', rng: 'np.random.Generator') -> 'PhysicalComponent | None'`

*Method.* Choose the next component, or ``None`` to scrap the Part.

**Example**

```python
destination = decision.choose(part, rng)
```

### `ScrapRoute.destinations(self) -> 'list[PhysicalComponent]'`

*Method.* Return all physical destinations possible during validation.

**Example**

```python
value = decision.destinations()
```

## `Separator`

```python
Separator(name: 'str', position: 'tuple[float, float]', width: 'float', depth: 'float', processing_time: 'Distribution | float | None' = None, processing_times: 'Mapping[str, Distribution | float] | None' = None, worker: 'Worker | Sequence[Worker] | ResourcePool | None' = None, required_skill: 'str | None' = None, capacity: 'int' = 1, setup_times: 'Mapping[tuple[str, str], Distribution | float] | None' = None, setup_worker: 'Worker | None' = None, failure_profile: 'FailureProfile | None' = None, shift_schedule: 'ShiftSchedule | None' = None, queue_discipline: 'str' = 'FIFO', outputs: 'Sequence[Any] | int' = 2, *, cycle: 'MachineCycle' = <factory>, equipment: 'Settings | None' = None, processing_rule: 'ProcessingTimeRule | None' = None) -> None
```

An unpacking/splitting station that splits one incoming Part into multiple outgoing Parts.

**Example**

```python
separator = Separator("Unpack", position=(60, 10), width=8, depth=8, processing_time=30, split_count=2)
```

### `Separator.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = separator.center
```

### `Separator.setup_time_for(self, prev_product: 'str | None', next_product: 'str') -> 'Distribution | None'`

*Method.* Return the changeover distribution when switching from ``prev_product`` to ``next_product``.

**Example**

```python
value = separator.setup_time_for()
```

### `Separator.time_for(self, product_name: 'str') -> 'Distribution'`

*Method.* Return the processing-time distribution for a Product name.

**Example**

```python
value = separator.time_for()
```

### `Separator.workers`

*Property.* Return assigned operators as a list (empty when a ResourcePool is used).

**Example**

```python
value = separator.workers
```

## `ShiftSchedule`

```python
ShiftSchedule(windows: 'list[tuple[float, float]]', cycle_duration: 'float' = 86400.0, preempt: 'bool' = False, name: 'str' = 'Shift') -> None
```

Repeating shift and break calendar in seconds.

``windows`` is a list of ``(start, end)`` on-shift intervals within each
``cycle_duration`` (default 86,400 s = 24 hours).

Example: ``ShiftSchedule([(0, 14_400), (16_200, 28_800)])`` models two
4-hour half-shifts separated by a 30-minute break.

**Example**

```python
shifts = ShiftSchedule([(0, 14_400), (16_200, 28_800)])
```

### `ShiftSchedule.is_on_shift(self, now: 'float') -> 'bool'`

*Method.* Return ``True`` if simulation time ``now`` falls inside an on-shift window.

**Example**

```python
value = shiftSchedule.is_on_shift()
```

### `ShiftSchedule.next_off_shift(self, now: 'float') -> 'float'`

*Method.* Return the next time ``>= now`` when the current on-shift window ends.

**Example**

```python
value = shiftSchedule.next_off_shift()
```

### `ShiftSchedule.next_on_shift(self, now: 'float') -> 'float'`

*Method.* Return the earliest time ``>= now`` when the schedule is on-shift.

**Example**

```python
value = shiftSchedule.next_on_shift()
```

## `SimulationError`

```python
SimulationError
```

Raised when a valid plant cannot complete a simulation.

**Example**

```python
try:
    plant.validate()
except SimulationError as error:
    print(error)
```

## `SimulationResult`

```python
SimulationResult(*, plant: 'Any', scheduled_duration: 'float', elapsed_time: 'float', seed: 'int | None', parts: 'list[Any]', completed_parts: 'list[Any]', scrapped_parts: 'list[Any]', metrics: 'Any', event_log_enabled: 'bool', simpy_environment: 'Any', simpy_resources: 'dict[str, Any]', warm_up: 'float' = 0.0) -> 'None'
```

The structured output from one :meth:`Plant.run` call.

**Example**

```python
result = plant.run(duration=3600, seed=42)
```

### `SimulationResult.animate(self, **kwargs: 'Any') -> 'Any'`

*Method.* Create a continuous Matplotlib animation and export GIF and MP4.

**Example**

```python
value = result.animate()
```

### `SimulationResult.assess(self, targets, costs=None)`

*Method.* Evaluate weighted targets and required constraints. Returns the score and evidence for each target.

**Example**

```python
score = result.assess([target], costs)
```

### `SimulationResult.average_lead_time`

*Property.* Mean Source creation-to-Sink arrival time for good units.

**Example**

```python
value = result.average_lead_time
```

### `SimulationResult.average_processing_time`

*Property.* Mean processing time per completed Part.

**Example**

```python
value = result.average_processing_time
```

### `SimulationResult.average_scrap_system_time`

*Property.* Mean creation-to-scrap time for scrapped Parts, in seconds.

Example: ``result.average_scrap_system_time`` reports quality-loss
exposure separately from good-unit lead time.

**Example**

```python
value = result.average_scrap_system_time
```

### `SimulationResult.average_transport_time`

*Property.* Mean loaded transport time per completed Part.

**Example**

```python
value = result.average_transport_time
```

### `SimulationResult.average_waiting_time`

*Property.* Mean wait for Machines, labor, transport, and downstream space.

**Example**

```python
value = result.average_waiting_time
```

### `SimulationResult.average_wip`

*Property.* Exact time-weighted average work in process.

**Example**

```python
value = result.average_wip
```

### `SimulationResult.bottleneck_analysis(self) -> 'pd.DataFrame'`

*Method.* Return instructor-facing multi-signal bottleneck scores.

This table is intentionally excluded from :meth:`report`.

**Example**

```python
value = result.bottleneck_analysis()
```

### `SimulationResult.buffer_metrics`

*Property.* Return time-weighted occupancy and full-time metrics for Buffers.

**Example**

```python
value = result.buffer_metrics
```

### `SimulationResult.dataframes(self) -> 'dict[str, pd.DataFrame]'`

*Method.* Return every standard table using stable export names.

**Example**

```python
value = result.dataframes()
```

### `SimulationResult.deliveries`

*Property.* Scheduled and automatic supply commitments including open orders.

**Example**

```python
value = result.deliveries
```

### `SimulationResult.dispositions`

*Property.* Staged siblings held, returned, quarantined or scrapped after a kit fails.

**Example**

```python
value = result.dispositions
```

### `SimulationResult.economics(self, costs=None)`

*Method.* Return costs, profit, annual ROI and payback using the supplied Costs or classroom defaults.

**Example**

```python
budget = result.economics(costs)
```

### `SimulationResult.event_log`

*Property.* Return event-level data when ``event_log=True`` was used.

**Example**

```python
value = result.event_log
```

### `SimulationResult.export_csv(self, path: 'str | Path' = 'outputs/csv') -> 'dict[str, Path]'`

*Method.* Export standard result tables to a directory of CSV files.

**Example**

```python
result.export_csv("outputs/csv")
```

### `SimulationResult.export_html(self, path: 'str | Path' = 'outputs/animations/viewer.html') -> 'Path'`

*Method.* Export a self-contained interactive 2D HTML5 Canvas viewer for this run.

**Example**

```python
result.export_html("outputs/animations/run.html")
```

### `SimulationResult.export_instructor_results(self, path: 'str | Path') -> 'Path'`

*Method.* Save expected KPIs and bottleneck evidence as machine-readable JSON.

**Example**

```python
result.export_instructor_results("expected.json")
```

### `SimulationResult.export_report(self, path='outputs/report.html', **kwargs)`

*Method.* Write a printable HTML report. Optional keywords are costs, ideal_cycles, targets and analyst. With the ai extra installed, pass a saved profile name or an Assistant as analyst to send metrics for interpretation.

**Example**

```python
result.export_report("outputs/report.html", targets=[target], costs=costs)
```

### `SimulationResult.from_to_matrix`

*Property.* Return From, To, Product, Trips, and distance movement data.

**Example**

```python
value = result.from_to_matrix
```

### `SimulationResult.genealogy`

*Property.* Part, stock lot, order, consumption and rejection records.

**Example**

```python
value = result.genealogy
```

### `SimulationResult.headline_metrics`

*Property.* Return headline KPIs as a two-column DataFrame.

**Example**

```python
value = result.headline_metrics
```

### `SimulationResult.input_log`

*Property.* Planned batches with release counts and actual admission times.

**Example**

```python
value = result.input_log
```

### `SimulationResult.inventory`

*Property.* Time-ordered stock events by source, including stockouts and receipts.

**Example**

```python
value = result.inventory
```

### `SimulationResult.kit_readiness`

*Property.* Time when all purchased inputs for each finished unit were available.

**Example**

```python
value = result.kit_readiness
```

### `SimulationResult.likely_bottleneck`

*Property.* Return the instructor-facing likely bottleneck Machine name.

**Example**

```python
value = result.likely_bottleneck
```

### `SimulationResult.little_law(self)`

*Method.* Check time-weighted WIP against clipped entity residence over the observation window.

**Example**

```python
value = result.little_law()
```

### `SimulationResult.machine_metrics`

*Property.* Return utilization, queue, and exact per-slot state accounting for every Machine.

**Example**

```python
value = result.machine_metrics
```

### `SimulationResult.machine_phases`

*Property.* Equipment tasks, durations, labor assignments, material lots and measurements.

**Example**

```python
value = result.machine_phases
```

### `SimulationResult.material_balance`

*Property.* Reconcile external inputs, stores, transformations and WIP by SKU.

**Example**

```python
value = result.material_balance
```

### `SimulationResult.maximum_wip`

*Property.* Largest instantaneous WIP observed.

**Example**

```python
value = result.maximum_wip
```

### `SimulationResult.observation_elapsed`

*Property.* Elapsed observation window excluding warm-up, in seconds.

**Example**

```python
value = result.observation_elapsed
```

### `SimulationResult.observation_scheduled`

*Property.* Scheduled observation window excluding warm-up, in seconds.

**Example**

```python
value = result.observation_scheduled
```

### `SimulationResult.oee(self, ideal_cycles=None)`

*Method.* Return availability, performance, quality and OEE by machine. Map machine names to ideal seconds per cycle.

**Example**

```python
equipment = result.oee({"Oven": 24})
```

### `SimulationResult.order_metrics`

*Property.* Order fulfillment, outstanding units, on-time count and total late seconds per order.

**Example**

```python
value = result.order_metrics
```

### `SimulationResult.part_history(self, part_id: 'str') -> 'pd.DataFrame'`

*Method.* Return the complete ordered history for one Part identifier.

**Example**

```python
history = result.part_history("Part-000001")
```

### `SimulationResult.part_metrics`

*Property.* Return one row per Part with terminal and accumulated values.

**Example**

```python
value = result.part_metrics
```

### `SimulationResult.planning_metrics`

*Property.* Plan attainment, unit fill and on-time in-full fractions for the run.

**Example**

```python
value = result.planning_metrics
```

### `SimulationResult.plot_cumulative_production(self, **kwargs: 'Any') -> 'Any'`

*Method.* Plot cumulative Sink arrivals over time.

**Example**

```python
value = result.plot_cumulative_production()
```

### `SimulationResult.plot_gantt(self, **kwargs: 'Any') -> 'Any'`

*Method.* Draw a horizontal Gantt chart of Machine states and Worker movements.

**Example**

```python
value = result.plot_gantt()
```

### `SimulationResult.plot_lead_times(self, **kwargs: 'Any') -> 'Any'`

*Method.* Draw the default Product lead-time box plot.

**Example**

```python
value = result.plot_lead_times()
```

### `SimulationResult.plot_machine_states(self, **kwargs: 'Any') -> 'Any'`

*Method.* Plot Machine time by PROCESSING/BLOCKED/STARVED/WAITING/IDLE state.

**Example**

```python
value = result.plot_machine_states()
```

### `SimulationResult.plot_queue_lengths(self, **kwargs: 'Any') -> 'Any'`

*Method.* Plot automatic Machine queue lengths over time.

**Example**

```python
value = result.plot_queue_lengths()
```

### `SimulationResult.plot_travel(self, **kwargs: 'Any') -> 'Any'`

*Method.* Plot material travel by Product.

**Example**

```python
value = result.plot_travel()
```

### `SimulationResult.plot_utilization(self, **kwargs: 'Any') -> 'Any'`

*Method.* Plot resource utilization.

**Example**

```python
value = result.plot_utilization()
```

### `SimulationResult.plot_wip(self, **kwargs: 'Any') -> 'Any'`

*Method.* Plot time-weighted WIP changes over time.

**Example**

```python
value = result.plot_wip()
```

### `SimulationResult.product_metrics`

*Property.* Return major KPIs grouped by Product.

**Example**

```python
value = result.product_metrics
```

### `SimulationResult.replay_inputs(self)`

*Method.* Return external injections as a directly reusable list of Arrival records.

**Example**

```python
value = result.replay_inputs()
```

### `SimulationResult.report(self) -> 'pd.DataFrame'`

*Method.* Print a beginner-friendly KPI table and return its DataFrame.

**Example**

```python
value = result.report()
```

### `SimulationResult.scrap_rate`

*Property.* Scrapped Parts divided by all terminal Parts.

**Example**

```python
value = result.scrap_rate
```

### `SimulationResult.simpy_environment`

*Property.* Return the completed underlying SimPy Environment for advanced inspection.

**Example**

```python
value = result.simpy_environment
```

### `SimulationResult.simpy_resources`

*Property.* Return categorized underlying SimPy resources for advanced inspection.

**Example**

```python
value = result.simpy_resources
```

### `SimulationResult.snapshot(self, at: 'float', **kwargs: 'Any') -> 'Any'`

*Method.* Draw a static reconstructed plant state at ``at`` seconds.

**Example**

```python
result.snapshot(at=7200)
```

### `SimulationResult.source_metrics`

*Property.* Return batch, release, and actual product-mix counts by Source.

**Example**

```python
value = result.source_metrics
```

### `SimulationResult.spaghetti_diagram(self, product: 'str | None' = None, **kwargs: 'Any') -> 'Any'`

*Method.* Draw material flows, optionally filtered to one Product.

**Example**

```python
value = result.spaghetti_diagram()
```

### `SimulationResult.stalls`

*Property.* Unfinished parts at event exhaustion, including possible deadlocks.

**Example**

```python
value = result.stalls
```

### `SimulationResult.stock_balance`

*Property.* Physical store balances. Issued materials leave stores for WIP.

**Example**

```python
value = result.stock_balance
```

### `SimulationResult.stock_transfers`

*Property.* Physical transfers, one row per unit including capacity waits.

**Example**

```python
value = result.stock_transfers
```

### `SimulationResult.supplier_metrics`

*Property.* Due deliveries, unit fill and on-time in-full delivery by supplier.

**Example**

```python
value = result.supplier_metrics
```

### `SimulationResult.throughput`

*Property.* Alias for scheduled throughput in units/hour.

**Example**

```python
value = result.throughput
```

### `SimulationResult.throughput_elapsed`

*Property.* Good units per elapsed hour, including WIP drain time (net of warm-up).

**Example**

```python
value = result.throughput_elapsed
```

### `SimulationResult.throughput_scheduled`

*Property.* Good units per scheduled hour, using the arrival window (net of warm-up).

**Example**

```python
value = result.throughput_scheduled
```

### `SimulationResult.total_material_travel_distance`

*Property.* Total loaded travel distance of all Parts, in feet.

**Example**

```python
value = result.total_material_travel_distance
```

### `SimulationResult.transporter_metrics`

*Property.* Return carrier trips, handling time, motion and reservation utilization.

**Example**

```python
value = result.transporter_metrics
```

### `SimulationResult.travel_distance_per_unit`

*Property.* Total material travel divided by good Units Produced.

**Example**

```python
value = result.travel_distance_per_unit
```

### `SimulationResult.units_by_product`

*Property.* Units Produced grouped by Product.

**Example**

```python
value = result.units_by_product
```

### `SimulationResult.units_by_sink`

*Property.* Units Produced grouped by Sink.

**Example**

```python
value = result.units_by_sink
```

### `SimulationResult.units_produced`

*Property.* Number of good units that physically reached a Sink.

**Example**

```python
value = result.units_produced
```

### `SimulationResult.units_scrapped`

*Property.* Number of Parts removed by ScrapRoute decisions.

**Example**

```python
value = result.units_scrapped
```

### `SimulationResult.value_stream(self)`

*Method.* Return recorded processing, waiting and transport steps by part. Requires recorded traces.

**Example**

```python
value = result.value_stream()
```

### `SimulationResult.view(self, path: 'str | Path | None' = None, *, open_browser: 'bool' = True) -> 'Path'`

*Method.* Export and optionally open the interactive 2D HTML5 viewer in a browser.

**Example**

```python
value = result.view()
```

### `SimulationResult.worker_metrics`

*Property.* Return distance, time, utilization, and idle time for Workers.

**Example**

```python
value = result.worker_metrics
```

### `SimulationResult.worker_spaghetti_diagram(self, worker: 'str | None' = None, **kwargs: 'Any') -> 'Any'`

*Method.* Draw recorded Worker movement paths.

**Example**

```python
value = result.worker_spaghetti_diagram()
```

## `Sink`

```python
Sink(name: 'str', position: 'tuple[float, float]', width: 'float', depth: 'float') -> None
```

A finished-goods location; a unit is produced only on arrival here.

**Example**

```python
sink = Sink("Shipping", (80, 20), 8, 8)
```

### `Sink.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = sink.center
```

## `SkillError`

```python
SkillError
```

Raised when an assigned worker lacks a required skill.

**Example**

```python
try:
    plant.validate()
except SkillError as error:
    print(error)
```

## `Source`

```python
Source(name: 'str', position: 'tuple[float, float]', width: 'float', depth: 'float', arrivals: 'Distribution | float' = <factory>, batch_size: 'int' = 1, products: 'Any' = None, product_mix: 'Mapping[Any, float] | None' = None, arrival_plan: 'Any' = None) -> None
```

A physical input area that generates Parts.

``arrivals`` is the time between batches in seconds. Products can be assigned
directly or inferred from Product routes that begin at this Source.

**Example**

```python
source = Source("Receiving", (5, 20), 8, 8, arrivals=60)
```

### `Source.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = source.center
```

## `Triangular`

```python
Triangular(low: 'float', mode: 'float', high: 'float') -> None
```

A triangular distribution with low, most-likely mode, and high.

**Example**

```python
distribution = Triangular(low=40, mode=60, high=90)
```

### `Triangular.sample(self, rng: 'np.random.Generator') -> 'float'`

*Method.* Return one nonnegative sample.

**Example**

```python
value = distribution.sample()
```

### `Triangular.to_config(self) -> 'dict[str, Any]'`

*Method.* Return a JSON-serializable description.

**Example**

```python
value = distribution.to_config()
```

## `Uniform`

```python
Uniform(low: 'float', high: 'float') -> None
```

A continuous uniform distribution between ``low`` and ``high``.

**Example**

```python
distribution = Uniform(low=50, high=70)
```

### `Uniform.sample(self, rng: 'np.random.Generator') -> 'float'`

*Method.* Return one nonnegative sample.

**Example**

```python
value = distribution.sample()
```

### `Uniform.to_config(self) -> 'dict[str, Any]'`

*Method.* Return a JSON-serializable description.

**Example**

```python
value = distribution.to_config()
```

## `Worker`

```python
Worker(name: 'str', position: 'tuple[float, float]', width: 'float' = 1.5, depth: 'float' = 1.5, speed: 'float' = 4.0, home_position: 'tuple[float, float] | None' = None, return_to_home_after: 'float | None' = None, skills: 'list[str] | str' = 'all', shift_schedule: 'ShiftSchedule | None' = None) -> None
```

An individual who can move material and/or operate Machines.

Example: ``Worker('Alex', (5, 5), skills=['transport', 'cutting'])``.

**Example**

```python
worker = Worker("Alex", position=(5, 5), skills="all")
```

### `Worker.center`

*Property.* Return the center point of the component footprint in feet.

**Example**

```python
value = worker.center
```

### `Worker.has_skill(self, skill: 'str | None') -> 'bool'`

*Method.* Return whether this Worker has ``skill``; ``skills='all'`` is universal.

**Example**

```python
can_transport = worker.has_skill("transport")
```

## `compare`

```python
compare(baseline: 'SimulationResult', *scenarios: 'SimulationResult', metrics: 'Sequence[str] | None' = None) -> 'ScenarioComparison'
```

Compare scenarios to the first (baseline) result.

**Example**

```python
comparison = compare(baseline, redesign)
```

## `compare_replications`

```python
compare_replications(baseline: 'ReplicationResult', scenario: 'ReplicationResult', metrics: 'Sequence[str] | None' = None) -> 'pd.DataFrame'
```

Compute paired-difference Student-t 95% CIs across Common Random Numbers replications.

**Example**

```python
comparison = compare_replications(rep_a, rep_b)
```
