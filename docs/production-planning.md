# Plan assembly orders

How can a plant ship 97% of its units but deliver only two of three orders in full? Run the [roller factory](examples/roller_orders.py) from a checkout to investigate.

```sh
uv run python examples/roller_orders.py
```

Open **outputs/roller_orders/comparison.html** to compare the planned and delayed deliveries on one clock. The planned run also has **report.html** and **replay.html**. The second run is in **delayed/**. In the replay, expand **Orders and stock** and move the clock. Under **Explore run**, select a roller to see its order, lot and input IDs. Look up those IDs in the genealogy CSV.

## Follow a roller through two shifts

The two product sizes have separate saws, lathes and presses. A forklift and driver deliver steel. Two AGVs carry work between cells. Fitters assemble the shafts and rollers. The lines share inspection, packing and shipping.

One roller needs a tube, a shaft assembly, two bearings and two seals. Each shaft requires a turned bar and two rings. The standard line opens with four completed shafts. For 60 rollers, the team builds 56 shafts using 56 bars and 112 rings. Stocked assemblies enter at the point of use and skip earlier operations.

| Order | Requested | Shipped | Due in seconds | Rejected |
| --- | ---: | ---: | ---: | ---: |
| Day | 60 | 57 | 28800 | 3 |
| Rush | 12 | 12 | 14400 | 0 |
| Night | 40 | 40 | 57600 | 0 |

These illustrative results use seed 42. Unit fill is 109/112. On-time, in-full delivery (OTIF) is 2/3 because every unit on the order must arrive by its due time. Add a separate supplemental order if you want to replace rejected units.

## What if the seal truck is late?

Eight heavy seals cover four rush rollers. Lot HS-01 brings the next 16 seals at hour 1.5 in the planned run and hour 5 in the delayed run. The rush order arrives at hour 2, during a 15-minute break. It is due at hour 4. The next 80 seals arrive at shift change for the night order.

With seed 42, both scenarios ship 109 rollers. The delayed delivery cuts on-time rush shipments from 12 to 4 and OTIF from 2/3 to 1/3. Check **deliveries.csv** and the kit readiness CSV to distinguish late supply from inspection rejects. These are illustrative single runs. Repeat with other seeds before estimating service reliability.

The example limits work in process to 36 physical parts and reserves materials per order. The two handlers carry small parts, and the AGVs share one charger. Processing times vary, and the spin tester has scheduled service and a longer heavy-roller test. Each shift includes a 15-minute break and 30-minute meal. Stations finish active cycles and pause new starts. Releases close 15 minutes before handover. Worker names represent staffed roles across shifts. Times and USD costs are assumptions.

Try `build(seal_delivery=3 * HOUR, wip_limit=24)` in the example. Compare the last on-time rush shipment and the number of kits waiting for material. The comparison dashboard accepts planning metrics such as `otif`, `fill_rate` and `on_time_units` through `export_comparison(..., metrics=[...])`.

## Build a small model without code

In **Create plant manually**, keep the default floor. In **components**, create these three rows with width and depth 4. Leave the optional display names empty.

| ID | Type | x | y | Other fields |
| --- | --- | ---: | ---: | --- |
| input | Source | 10 | 10 | Orders supply the quantities |
| press | Combiner | 40 | 25 | Processing time 5, output product Kit |
| dock | Sink | 80 | 10 | |

1. In **products**, enter ID **Bolt** and route **input,press**. Add **Kit** with route **press,dock**.
2. In **connections**, choose **Fill handoffs**. Keep both direct for this exercise. For a staffed forklift, enter the forklift ID and driver ID joined by a plus sign. Pools use a comma-separated list of member IDs.
3. In **bom**, enter parent **Kit**, component **Bolt** and quantity **2**.
4. In **orders**, enter name **Batch**, product **Kit**, quantity **3** and due **45**. In **inventory**, enter SKU **Bolt**, location **Bin** and initial **6**.
5. Choose **Save and review**, approve and run. Six bolts make three kits. Reduce opening stock to five and repeat. The last kit waits for a bolt. Add a receipt for one bolt at 30 seconds and check the new delivery time.

Table times use elapsed seconds from simulation start, even if equipment times are entered in minutes. Source references use the displayed component name or its ID when unnamed. Product and connection routes always use IDs. A calendar controls new releases. A machine shift controls processing.

## Set demand in Python

For a source starting a product named Tube, choose a timed sequence or variable rate. Each row represents a batch. Times at the run cutoff are excluded. Equal times preserve input order.

```python
from manufacturing_sim_s import Arrival, ArrivalSchedule, RateSchedule, RateWindow, Source

sequence = ArrivalSchedule(
    [Arrival(0, "Tube", 4, lot="A"), Arrival(90, "Tube", 2, lot="B")],
    repeat=600, delay=30, max_units=20,
)
source = Source("Steel", (5, 5), 5, 5, arrival_plan=sequence)
variable = RateSchedule([RateWindow(0, 7200, 45, "Tube"), RateWindow(7200, 8000, 0)])
```

Assign `source.arrival_plan = variable` to try a Poisson stream of 45 batches per hour for two hours. Gaps generate no demand. Zero repeat means one cycle. Zero max_events or max_units means no limit. Existing interval sources keep their original behavior.

For order-driven production, leave the source arrival plan empty. Attach the following plan to a plant with a Bolt route from **input** to **press** and a Kit route from **press** to **dock**. The combiner recipe must match the bill of materials.

```python
from manufacturing_sim_s import Calendar, ProductionOrder, ProductionPlan, StockItem

plan = ProductionPlan(
    orders=[ProductionOrder("Batch", "Kit", 3, due=45)],
    bom={"Kit": {"Bolt": 2}},
    inventory=[StockItem("Bolt", "Bin", initial=6)],
    calendars=[Calendar("input", 10, 40)],
)
plan.to_csv("factory_data")
plant.production_plan = ProductionPlan.from_csv("factory_data")
run = plant.run(60, seed=42)
print(run.order_metrics)
print(run.material_balance)
```

Orders reserve available stock at release. Remaining make requirements expand recursively. A leaf with a stock account waits for material. A leaf without an account has unlimited supply. The first account for a SKU supplies production. Use [warehouse transfers](inventory.md) to replenish it from other locations. FIFO lot rotation is the default. Reservations can expire or be released on cancellation or rejection. Among ready orders, higher priority wins, then earlier due time. Release windows include their start and exclude their end. When a global WIP cap is set, the engine waits for complete material sets and admits deeper requirements first to avoid filling every slot with partial kits. The kits CSV shows material readiness. A blocked request stays pending. Admitted work can finish after cutoff.

Set a positive stock lot size to purchase more when available plus on-order minus waiting demand reaches the reorder point plus safety stock. Lead time is fixed unless a maximum is supplied, in which case it varies uniformly. Use the receipts table for dated partial deliveries. Unit cost replaces the default input cost for priced stock. Holding cost covers store and WIP unit-hours.

## Events, tables and optional assistants

Use `plan.inject(120, "Tray", 2)` before a run or add `Trigger("machine", "Press", "Tray", max_events=10)` to the triggers list. The Tray source must be independent of order-driven sources. Events can also use **fulfilled** with an order name or **inventory** with an SKU and a downward availability threshold. A source with only events has no background stream. Add a schedule explicitly to combine both. Use `run.replay_inputs()` as the injections on a fresh plan. Internal triggers are evaluated again during replay.

- **CSV** — Export templates with `ProductionPlan().to_csv("factory_data")`. Edit orders, bom, inventory, receipts, suppliers, transfers, stock_actions, inventory_policy, calendars, schedules, arrivals, rates, triggers and injections. Keep UTF-8 headers. Arrival attributes use a JSON object. Use **Download CSV** and **Replace rows from CSV** on individual desktop tables.
- **Other data sources** — Pass a dictionary of table names and row dictionaries to `ProductionPlan.from_records(tables)`. For a spreadsheet or database adapter, convert each DataFrame with `frame.to_dict("records")`. For a complete draft, `draft.export_tables(folder)` includes products and connections. Review the copy returned by `draft.with_tables(folder)`.
- **AI and MCP** — Use draft version 2 and the same records under `production`. Replace a table through `update_draft` with a key such as `production.orders`. Review the new revision before running. Processing and maintenance add-ons can target assembly stations. Optional interpretation receives aggregate planning metrics.

## Verify a run

Use `result.export_csv(folder)` to inspect each release, stock transaction, kit and order. For each SKU, include count gains and losses, expiry, disposal and units in transit when reconciling opening stock, receipts, production, consumption, shipments, scrap, closing stores and WIP. The material balance difference should be zero. Empty stock measures time with no unreserved units.

Planning totals cover the entire order book including warm-up. Fill rate includes drained shipments. Schedule attainment counts shipments by cutoff for orders due within the schedule. OTIF uses each due order's own deadline. Undefined ratios are empty. A pending release has no physical part yet. Inspect stalls separately for incomplete kits or blocked parts.
