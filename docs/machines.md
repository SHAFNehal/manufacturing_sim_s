# Production machines

New to machine cycles? Start with the [two-bracket tutorial](tutorials/machine-tending.md).

How much of an operator's shift does a CNC cell really need? Run the [machine tending example](examples/machine_tending.py) from the repository root. The model has two spindles, one operator, one service technician, a gauge and a packing station.

```bash
uv run python examples/machine_tending.py
```

Open **outputs/animations/machine_tending/comparison.html**. The Attended and Unattended folders also contain the plant JSON, report, replay and CSV tables. Both scenarios use seed 42, eight brackets, two brackets per carton and a 240-second window.

| Model | Shipped | Last shipment | Lee's machine labor |
| --- | ---: | ---: | ---: |
| Operator stays through cutting | 8 | 221.38 s | 188 s |
| Operator leaves during cutting | 8 | 138.38 s | 32 s |

The 32 seconds come from eight loads at two seconds, eight unloads at one second and four cleanings at two seconds. Walking and waits are separate. The modeled savings depend on the cycle times and staffing assumptions. Try increasing the load time or giving both spindles the same fixture. Compare the last shipment and the operator's active time.

## Start with a machine

```python
from manufacturing_sim_s import CNC, Machine, MachineCycle, Worker

lee = Worker("Lee", (33.25, 23.25), skills=["machining"])
mill = Machine(
    "CNC", (30, 20), 8, 8, capacity=2, processing_time=2,
    equipment=CNC(cuts="drill:8,finish:6", magazine=2, tool_change=1,
                  tool_life=3, replacement_time=3),
    worker=lee, required_skill="machining",
    cycle=MachineCycle(load_time=2, unload_time=1, unattended=True,
                       clean_time=2, clean_every=2),
)
```

Register Lee and the station with the plant and connect the product route as in the example. The first cycle on each slot has 2 seconds of base processing, 14 seconds of cuts and two 1-second tool changes. Load and unload are additional. Tool age, installed tool and changeover history are independent per slot.

Use `Machine` alone for a measured processing time. Choose `Combiner` for recipe-based assembly or `Separator` to split a part. The equipment profiles below attach to an ordinary `Machine`. They share the same routing, shifts, breakdowns and queues.

## Equipment profiles

Set `processing_time` to the base duration that remains after accounting for the work below. Zero is valid when a profile models the entire cycle. Python times are seconds, lengths are feet and rates are per minute. These are discrete-event timing models. Calibrate the inputs with plant observations.

| Python equipment setting | Cycle behavior |
| --- | --- |
| `CNC(cuts="rough:12,finish:5", magazine=2)` | Operations use named tools in order. Include the first tool change. A tool life of zero disables replacement. |
| `Lathe(revolutions=300, rpm=600)` | Adds 30 s of turning. Also accepts CNC tool settings. |
| `Mill(path_length=2, feed=6)` | Adds 20 s for the tool path. Also accepts CNC tool settings. |
| `Press(strokes=3, strokes_per_minute=60, die_change=45)` | Adds 3 s per cycle and 45 s when the product changes. |
| `InjectionMolder(cavities=3, cooling_time=8)` | Each input shot cools for 8 s and produces three traceable units. |
| `Furnace(batch_min=2, batch_max=6, heating_time=60, cooling_time=45)` | Heat a same-product batch, soak for the base time and cool. |
| `RobotCell(robot="Arm", reach=6, pick_distance=2, place_distance=5, pick_time=2, place_time=1)` | Check radial distances against reach. Cells sharing an arm name serialize access. Base time covers movement. |
| `Welder(seam_length=2, weld_speed=4)` | Adds 30 s of arc time. Use a shared fixture and supply account for wire. |
| `Gauge(nominal=20, tolerance=.05, drift=.01, calibrate_every=4, calibration_time=3)` | Compare a numeric part attribute to inclusive limits. Bias, normal error and drift affect the reading. Recalibration resets drift. |
| `Packer(pack_size=4)` | Wait for four units of one product. Group them under a common container ID. |
| `Palletizer(rows=2, columns=3, layers=4, layer_time=5)` | Wait for 24 units and add 20 s. Record each layer, row and column starting at one. |
| `Printer3D(tray_size=4, material_per_part=2, deposition_rate=6)` | Build up to four available units together. Add 20 s per unit. Select a consumable to deduct material. |
| `ManualStation(learning=.1, minimum_factor=.7, fatigue_per_hour=.04, ergonomic_factor=1.1, rest_after=3600, rest_time=300)` | Require an operator. Adjust time by experience, active manual work since rest and a task multiplier. |

The manual model uses the slower crew member's multiplier. Practice scales by `max(minimum_factor, (1 + completed_cycles) ** -learning)`. Fatigue scales by `1 + fatigue_per_hour * active_hours`. Recovery occurs before the next cycle once the threshold is reached. These are illustrative modeling coefficients.

The gauge reads the attribute named by `dimension`, defaulting to the nominal value when absent. Values outside the band go to scrap. Use the genealogy and phase tables to inspect measurements. An optional probabilistic inspection rule can reject further units.

Packaging, palletizing and tray processing preserve individual part identities. A partial group below its minimum remains unfinished. Allow enough WIP for a full group. Use either the equipment batch parameters or a separate `Operations.batches` rule for a given group.

## Staffing and supplies

- `MachineCycle()` defaults to zero load, unload and cleaning times. By default the worker stays during processing. Set `unattended=True` to release labor between tasks. Loading, unloading and cleaning use the assigned machine worker unless overridden. With no assigned worker these tasks are automatic.
- Set `loader`, `unloader`, `cleaner` and `technician` to registered worker or pool names in Python. The technician performs scheduled maintenance and calibration. Assign breakdown repairs separately with `FailureProfile.repair_worker`. Use `setup_worker` for product and die changes.
- A worker list requires the whole crew. A pool selects one eligible worker. Generic and manual cycles divide the processing time by the crew size unless `machine_paced=True`. Other profiles use the equipment rate regardless of crew size.
- Identical nonempty `fixture` names share one exclusive fixture across slots or stations. A shared fixture or robot stays reserved through unloading and cleaning.
- Set `consumable="Carton", units_per_cycle=1` and add a [stock account](inventory.md) for Carton. The material can be a supply-only SKU. Printing multiplies the quantity by material per part and tray occupancy. Missing supplies delay the cycle. Check stalls and waiting stock when a run cannot finish.
- A production order on a linear, same-product source route with a fixed split releases enough inputs to cover demand. A three-cavity station needs two shots for five units. All six physical outputs proceed downstream and the extra unit carries `surplus_for` in genealogy. For branches or mixed output products, schedule the input quantities explicitly.

## Desktop, AI and MCP

In **Create plant manually**, open **Components** and select the profile name as the type. Enter the base processing time and fill the relevant columns. Leave optional settings blank for the defaults in the [API reference](api-reference.md). Use component IDs for assigned people and pool IDs for shared crews. The same fields are available to assistants through the draft schema and MCP.

- Use plant units for times and lengths. Rate fields are per minute. The cuts field always uses seconds, such as `drill:8,finish:6`. Planning tables use seconds.
- Enter shifts as `0-240,270-480` for an eight-hour shift with a break when using minutes. Set the cycle to 1440 for a repeating day. Use `changeovers` such as `A>B:5,B>A:8`.
- For a Separator choose either `outputs` for a count or `output_products` for a comma-separated list. End the incoming product route at a named-output separator and begin each child route there. Counted outputs continue on the input route.
- Select **Explore run** in the replay to inspect the equipment name and state history. The report and machine phases CSV give per-slot timing, picks, cuts, measurements, material lots and worker assignments. Phase intervals include interruptions. Use machine state totals for productive time.

## Reliability and measurement windows

Busy-time failures use independent clocks per slot. Preemptive failures pause the cycle, repair and resume. For a nonpreemptive busy-time failure the current cycle finishes and repair runs before the next job on that slot. Calendar failures affect the whole station, with nonpreemptive repairs waiting for active processing to stop. The time between failures must be positive and finite.

Machine and worker shifts gate new work. Preemptive shifts pause active processing. Setup, tending and service tasks already started finish across a boundary. A worker cannot simultaneously operate and repair a failed machine. Review validation errors for cyclic assignments or missing skills.

Scheduled utilization counts processing inside the observed schedule. Elapsed utilization includes draining work. Idle closures count as off shift in [OEE](operations-study.md). Worker activity excludes the portion of travel, repair and operation before warm-up.
