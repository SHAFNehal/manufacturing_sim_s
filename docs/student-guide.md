# Student Guide

## Build a valid plant

Positions are the bottom-left corners of footprints. Keep every stationary Source, Machine, Buffer, and Sink within the plant and at least six feet from the next footprint. `plant.validate()` reports missing connections, invalid assignments, insufficient skills, and layout problems before simulation.

Workers remain where their last task ended. Manual transport is:

1. wait for the Worker;
2. Worker travels empty to pickup;
3. Worker carries the Part to its destination;
4. Worker remains there.

A Machine's assigned Worker is occupied for the full operation. Multiple assigned operators divide base processing time perfectly. Forklifts require both equipment and an assigned Worker; AGVs are autonomous.

For a step-by-step build, see the [layout tutorials](tutorials/index.md). They explain coordinate planning, route connections, material-handling choices, reusable configuration, and redesign experiments.

## Interpret output

`result.headline_metrics` contains the primary KPIs. Scheduled throughput uses the configured arrival window; elapsed throughput includes WIP drain time. Lead time includes waiting, movement, processing, blocking, and resource delays. Average WIP and queue/Buffer occupancy are time-weighted.

Use resource tables directly:

```python
result.machine_metrics
result.worker_metrics
result.transporter_metrics
result.buffer_metrics
result.product_metrics
result.from_to_matrix
```

Product metrics include scheduled and elapsed throughput, lead and waiting
times, exact time-weighted WIP, maximum WIP, travel, and scrap system time.
Good-unit lead time and creation-to-scrap system time are reported separately.

Form a bottleneck hypothesis from the console report before enabling the viewer’s bottleneck outline. Use utilization, queue accumulation, waiting, blocking, and travel evidence to form an engineering conclusion.

## Experiments

Copy before changing a scenario:

```python
redesign = plant.copy()
redesign.name = "Redesign 1"
redesign.move(machine, (40, 20))
redesign_result = redesign.run(seed=42)
comparison = compare(baseline_result, redesign_result)
```

Use fixed seeds for graded stochastic work. Export CSV results, inspect runs interactively with `result.export_html(...)`, and write a conclusion that connects hypothesis, evidence, and engineering implications. For Labs 10–12, see [Advanced Features](advanced-features.md) for breakdowns, setups, shifts, warm-up, A* routing, `ResourcePool`, `Experiment`, `Optimizer`, and `PlantEnv`.

## Operations labs

Run each notebook from the top using the repository environment. The model is included in each notebook. The standalone [operations study](operations-study.md) uses seed 42. Course runs use **4380** so your reference values may differ from that example. Leave the reference run intact and record your change in the experiment cell.

| Lab | Decision | Evidence to submit |
| --- | --- | --- |
| 13 · Orders and batches | Choose an oven batch size for 16 plates, including four rush units. | Reconcile shipped, scrapped and unfinished parts. List on-time units by order, the first stockout and a traced rush part. |
| 14 · Traffic and charging | Decide whether a second charging plug is worthwhile. | Compare plug wait, traffic wait, empty distance and lead time. Explain one interaction with the replay. |
| 15 · Economics and assessment | Recommend a batch size across five matched seeds. | Include the paired lead-time interval, mean unit costs, score distribution, OEE calculation, holding-cost sensitivity and original HTML report. |

Find the HTML files in `outputs/animations/`. Open them locally in a browser. In **Explore run**, choose a product and part, press **Next** to pause at the next event, and click the machine state strip to seek. The heatmap shows vehicle distance over the recorded run. Use the transport table to quantify delays.

Check `result.stalls` before drawing conclusions. A strict minimum batch can leave units waiting after arrivals stop. Compare `result.little_law()["expected_wip"]` with measured average WIP. The calculation includes unfinished residence up to the end of observation. A successful check alone cannot establish that every order shipped.

## AI and local extensions

Use a fresh local kernel from `uv sync --extra ai`. Start with the [desktop guide](assistant.md). The examples use prepared responses and temporary projects. No API key is required. Submit the baseline, one controlled change and a conclusion supported by the measured difference.

- [16 Guided Simulation](labs/student/Lab_16_Guided_Simulation.ipynb)
- [17 Sketch Review](labs/student/Lab_17_Sketch_Review.ipynb)
- [18 Model Providers](labs/student/Lab_18_Model_Providers.ipynb)
- [19 Evidence](labs/student/Lab_19_Evidence.ipynb)
- [20 Optimization](labs/student/Lab_20_Optimization.ipynb)
- [21 Extension](labs/student/Lab_21_Extension.ipynb)
- [22 Equipment Rule](labs/student/Lab_22_Equipment_Rule.ipynb)
- [23 Reusable Addons](labs/student/Lab_23_Reusable_Addons.ipynb)
