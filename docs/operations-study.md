# Operations study

[Preview the batch comparison](demo/batches.html) or [download the script](examples/operations_study.py). Run `uv run python examples/operations_study.py` from the repository root. Open the three files under `outputs/animations/` in a browser. They work offline. No server is required.

- **operations.html** replays a 16-unit order book with two AGVs. Feed moves plates east from Stores to the oven. Ship takes them northeast to Dispatch. Both designs use the same floor plan. Expand **Explore run**, select a product and a part, then press **Next** to pause and advance one distinct event time. Click the machine state strip to seek. The history lists the selected part's entire journey. The teal ring follows it while it is in the plant.
- **comparison.html** compares ovens running two or four units per cycle over five seeds, 42–46. Both replays show seed 42 on a common clock. Look for a difference in lead time even when both plants ship the same number of units.
- **report.html** shows the four-unit design for seed 42. It includes a ten-point assessment, order fulfillment, OEE, costs, machine evidence, Little’s Law and waste indicators. Use the browser's print command to save a PDF.

For the classroom version, see [Labs 13–15](student-guide.md#operations-labs). Their starting seed is 4380. The [instructor guide](instructor-guide.md#operations-labs-and-reference-checks) includes reference checks.

## Read a replay

The time slider starts at the warm-up boundary. The charts show cumulative good completions per elapsed observation hour, current work in progress and the selected machine’s waiting count. A batch queue includes parts awaiting the minimum. Each chart scales to its own observed peak. Queues exclude parts still in explicit upstream buffers. The product filter controls routes and part markers. Plant metrics, vehicles, machine states and overlays remain plant-wide.

The traffic overlay estimates vehicle distance in five-foot cells across the recorded run. Darker cells indicate more travel. A crossing with a long wait can have little travel, so also check `result.transporter_metrics.traffic_wait`. The bottleneck outline uses the existing utilization, queue length and waiting-time score. Test the hypothesis by changing one parameter and comparing replications. Full-run summaries stay fixed during playback. Replays require `record_traces=True` (the default).

## Configure a plant

All settings use seconds and feet. Pass an `Operations` instance to `Plant(..., operations=rules)` or assign it before running. The example below also works with the plant returned by `build("Study", 2)` in the worked example.

```python
from manufacturing_sim_s import Batch, Inspection, Maintenance, Operations, Order, Stock

rules = Operations(
    orders=[Order("A", "Plate", quantity=8, release=0, due=240, priority=2)],
    stock={"Stores": Stock(initial=4, reorder_point=1, safety_stock=1, lot=4, lead_time=30)},
    batches={"Oven": Batch(minimum=2, maximum=4)},
    maintenance={"Oven": Maintenance(interval=120, duration=15)},
    inspection={"Oven": Inspection(defect=0.05, detection=0.9)},
    station=(30, 6), chargers=1, range_ft=500, charge_seconds=30,
)
plant.operations = rules
result = plant.run(duration=600, seed=42, event_log=True)
print(result.order_metrics)
print(result.inventory)
print(result.transporter_metrics)
print(result.stalls)
```

In this variation, eight releases can form groups of two, three, and two. With seed 42, one part remains at the oven. Inspect `result.stalls`, change the maximum to two and rerun to see why the batch size matters.

Empty collections disable their respective production rules. Use exact source and ordinary machine names. Existing models gain both fleet constraints by default. Settings persist in the JSON plant configuration for supported component types.

| Rule | Behavior and defaults |
| --- | --- |
| Orders | Each order names a source-starting product. Orders replace stochastic arrivals at that source. Release and due dates are absolute seconds. Release defaults to 0, priority to 0. Among ready lines, higher priority wins, then earliest due date. The machine's queue discipline still governs service. Quantity counts releases, with no automatic replacement of scrap. |
| Stock | One raw unit per release. Start with 20. At or below reorder point 5 plus safety stock 2, order 20 with a 60 s lead. One lot may be outstanding. Safety stock raises the trigger and can be consumed. A stockout delays release. Deliveries at or after the arrival cutoff are excluded. |
| Pull | Use `plant.conwip_limit = 8` to cap releases and `plant.add_kanban(source, oven, cards=4)` to limit the loop. Cards return on departure from the downstream station or on terminal removal. Allow enough cards, inventory and WIP to form batches. |
| Batches | Each product waits separately. At least 2 units form a batch, with up to 4 when the slot opens. One processing sample, setup and set of operators serve the group. Each member is inspected and routed individually. A final undersized group remains unfinished. |
| Maintenance | The first cycle starting at or after 3,600 s triggers 120 s of preventive downtime per slot. The interval restarts at service completion. Service uses no repair worker and does not interrupt a running cycle. |
| Inspection | Each visit has a 2% defect probability and 95% conditional detection probability. Detected defects go to scrap. Misses carry the `escaped_defect` attribute and can ship. Both affect station quality. Use the existing `ReworkRoute` for explicit rework loops. |

Order progress and inventory history cover the entire order book, including warm-up. Tardiness sums positive lateness in seconds across shipped units. Outstanding includes unreleased and scrapped units. Order fulfillment assumes a source-to-sink product with the same identity. Assembly and splitting create new identities. Production KPIs count completions after warm-up.

### Traffic and charging

By default, AGVs and forklifts reserve their whole path for the motion interval, including empty returns. Intersecting paths, shared endpoints and overlaps serialize. Disjoint paths can run concurrently. This deliberately conservative model avoids circular waits for individual intersections. It ignores vehicle width, parked vehicles and pedestrians. It can increase simulated delays in existing plants. `result.stalls` lists parts stranded at event exhaustion. The event log marks possible deadlock. An incomplete batch or assembly can also cause this warning.

AGVs start full. Each foot consumes 1/50,000 of a charge. A projected reserve below 10% triggers a top-up before departure. Charging time is proportional to the missing fraction, with 900 s for a full charge. The default is one shared opportunity charger available at the current stop. Set `station=(x, y)` for a fixed station with `chargers` simultaneous plugs. The AGV travels empty to the station and back before the requested leg. The range must cover a feasible return. Infeasible legs raise `SimulationError`. Inspect charge count, remaining fraction, plug wait, charging time and traffic wait in `transporter_metrics`. Workers and forklifts do not consume battery power.

For a sensitivity test, copy the plant and set `copy.operations.traffic = False` and/or `copy.operations.battery = False`. Both switches default to true, including when loading older JSON files.

## Compare designs

```python
from manufacturing_sim_s import Costs, export_comparison

alternative = plant.copy()
alternative.name = "Two charging plugs"
alternative.operations.chargers = 2
groups = [p.run_replications(5, duration=600, seed=42) for p in (plant, alternative)]
export_comparison(groups, "outputs/animations/plugs.html",
                  metrics=["units_produced", "average_lead_time", "cost_per_unit"],
                  costs=Costs(price=18))
```

Replicated columns give means and two-sided 95% Student-t intervals for each scenario. Deltas compare means to the first column. These intervals do not test paired differences. For single runs use `compare(a, b).export_html()`. You can pass a list of cost models to `export_comparison`, one per scenario. The common replay starts at the latest warm-up and holds shorter runs at their final frame. Missing cost per unit is shown as a dash when a run has no output.

## Economics and effectiveness

The following classroom assumptions are configurable. Replace them with measured rates before making decisions.

```python
from manufacturing_sim_s import Costs, Target

costs = Costs(price=18, purchase=12000, wage=28, state_kw={"PROCESSING": 6, "DOWN": 0})
print(result.economics(costs))
print(result.oee({"Oven": 24}))
print(result.little_law())
print(result.value_stream())
```

| Cost input | Default calculation in USD |
| --- | --- |
| Capital | 10,000 purchase plus 1,000 installation per machine, depreciated over 20,000 hours |
| Revenue and material | 25 per sink completion and 5 per source unit released |
| Labor and handling | 25 per worker per elapsed hour, 8 per vehicle motion hour |
| Inventory | 0.05 per WIP unit-hour |
| Quality | 3 per scrap, 2 per counted rework |
| Energy | 0.12 per kWh. Slot power in kW is 4 processing, 2 setup, 0.1 down, 0 off shift and 0.4 otherwise. A supplied state map replaces the default map. Unspecified states use idle power. |
| Downtime | 30 per down slot-hour plus optional lost output cost (default 0). Avoid counting lost sales twice. |

The observation window includes drain time and excludes warm-up. Cost per shipped unit divides expenses including depreciation by shipments. Profit subtracts expenses from revenue. Annual ROI is annualized profit divided by capital, as a fraction. Annualization assumes 2,000 similar hours per year. Simple payback divides capital by annualized profit plus annual depreciation. Missing denominators and nonpositive cash flow for payback return `None`. These are scenario-level estimates. For example, two shipments at 10 each with 2 material per release and zero other costs yield 16 profit.

OEE multiplies three fractions. Planned slot-seconds exclude recorded off-shift time, including closed intervals when no job was waiting. Scheduled utilization excludes processing after the arrival cutoff. Elapsed utilization includes it. See [machine timing](machines.md#reliability-and-measurement-windows) for shifts and warm-up. Availability removes downtime and setup from planned time. Performance divides ideal seconds per cycle times completed cycles by available seconds, capped at one. Without an ideal time, recorded processing seconds proxy for ideal work. Quality counts units without an inspection defect at that machine divided by units processed there. Other routing scrap is reported separately. A batch counts as one cycle. In a 40 s window with two 4 s cycles, 5 s down and no rejects, OEE is (35/40) × (8/35) × 1 = 20%.

## Grade a challenge

```python
targets = [
    Target("units_produced", ">=", 6, points=6),
    Target("cost_per_unit", "<=", 8, points=4),
    Target("vehicles", "<=", 2, points=0, required=True),
    Target("unfinished", "==", 0, points=0, required=True),
]
print(result.assess(targets, costs))
result.export_report("outputs/animations/assessment.html", costs=costs,
                     ideal_cycles={"Oven": 24}, targets=targets)
```

Targets accept replication metrics, economics keys, scrap rate, machine, worker and vehicle counts (`machines`, `workers`, `vehicles`) and `unfinished`. Points default to one. A failed required constraint sets the score to zero. Undefined values fail. The report lists the evidence and threshold for each criterion.

The Little’s Law check compares integrated WIP with entity count per second times mean residence clipped to the observation window. It includes scrap, consumed parts and unfinished entities. This checks finite-window accounting without assuming steady state. The report maps the first recorded part of each product and aggregates activity times across parts. Waiting, movement, inventory, rework and scrap are waste indicators. Use recorded traces for value-stream details.
