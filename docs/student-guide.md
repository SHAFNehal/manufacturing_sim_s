---
description: Set up a course notebook, check your plant, compare experiments and prepare a submission with measured evidence.
---

# Student guide

Use the [course catalog](labs.md) to choose a lab. Start with the question in the notebook. Predict what will change, then use the simulation to test your prediction.

## Before you start

1. **Choose a workspace.** For Labs 01–15, open the notebook in Jupyter or upload it to [Google Colab](https://colab.research.google.com/). The first cell checks for the simulator.
2. **Set up a local kernel for the full course.** Run `uv sync --extra ai` from the project root and select the project's Python environment in Jupyter. Labs 16–23 use prepared responses and temporary projects. No provider account or API key is required.
3. **Run the reference model.** Start with a fresh kernel and run the cells in order. Keep the baseline intact and record its seed, duration and units before editing.

## What to submit

- **Question and prediction.** State the decision you are testing and the outcome you expect.
- **Controlled change.** Identify the parameter you changed and the assumptions you held fixed.
- **Evidence.** Report the baseline, alternative and difference with units. Include the plot, table or replay requested in your notebook.
- **Recommendation.** Explain what the evidence supports, one limitation and what you would test next.

## Build a valid plant

For [foundations](labs.md#foundations) and [layout exercises](labs.md#layout-and-material-handling), trace one part from its source to its destination. Use the [layout tutorials](tutorials/index.md) to check each step.

| Check | What to verify |
| --- | --- |
| Footprints | Use bottom-left coordinates and keep equipment inside the plant. The default clearance between stationary footprints is six feet. |
| Routes | Connect each consecutive pair of stations. Run `plant.validate()` to catch missing connections, invalid assignments and skill mismatches. |
| Manual transport | The worker travels empty to pickup, carries the part and stays at the destination until the next task. Include the empty trip. |
| Staffing | A generic machine keeps its crew during processing and divides base time by crew size by default. [Machine tending](tutorials/machine-tending.md) lets workers leave during automatic cycles. A forklift needs a driver. An AGV operates independently. |

## Interpret output

Start with `result.headline_metrics`. Make a bottleneck prediction before turning on the replay outline. Look for a persistent queue, high utilization or long waits and check whether travel or blocking explains the delay.

| Question | Evidence to inspect |
| --- | --- |
| How fast did the plant ship? | Scheduled throughput uses the arrival window. Elapsed throughput includes time spent finishing work after arrivals stop. |
| Where did time go? | `result.machine_metrics` separates processing, waiting and blocking. Use `result.machine_phases` to check loading, tool changes and shared resource waits on configured stations. Use `result.buffer_metrics` for time-weighted occupancy. |
| Who moved the material? | Read `result.worker_metrics` and `result.transporter_metrics` alongside `result.from_to_matrix`. |
| Which product was affected? | `result.product_metrics` separates good-unit lead time from time to scrap and reports travel, throughput and work in progress (WIP). |

## Experiments

For [experiments and design](labs.md#experiments-and-design), copy the plant before changing it. This example uses the [assembly tutorial](tutorials/first-layout.md) and moves only Cutting. Use the assigned seed and duration for graded runs.

```python
from manufacturing_sim_s import compare

baseline = plant.run(duration=3600, seed=42)
redesign = plant.copy()
redesign.name = "Move cutting"
redesign.move(cutting, (34, 44))
redesign.validate()
trial = redesign.run(duration=3600, seed=42)
compare(baseline, trial).export_html("outputs/animations/redesign.html")
```

Export the tables with `trial.export_csv()`. Open the HTML comparison locally to see both runs on the same clock. For [advanced simulation](labs.md#advanced-simulation), use the [feature guide](advanced-features.md) to check shift calendars, routing policies, warm-up and search settings.

## Operations labs

The [operations exercises](labs.md#operations-and-economics) share an oven line. The notebooks start with seed **4380**. The standalone [operations study](operations-study.md) uses **42**.

| Lab | Decision | Evidence to submit |
| --- | --- | --- |
| 13 · Orders and batches | Choose an oven batch size for 16 plates, including four rush units. | Reconcile shipped, scrapped and unfinished parts. List on-time units by order, the first stockout and a traced rush part. |
| 14 · Traffic and charging | Decide whether a second charging plug is worthwhile. | Compare plug wait, traffic wait, empty distance and lead time. Explain one interaction with the replay. |
| 15 · Economics and assessment | Recommend a batch size across five matched seeds. | Include the paired lead-time interval, mean unit costs, score distribution, OEE calculation, holding-cost sensitivity and original HTML report. |

Open the files in `outputs/animations/`. In **Explore run**, select a part and press **Next** to advance one event. The machine state strip lets you seek to an interruption. Use the heatmap to locate busy routes and the transport table to measure delays.

Check `result.stalls` for parts left behind by a minimum batch size. Compare `result.little_law()["expected_wip"]` with measured WIP. The calculation counts time spent by incomplete parts, so it can agree even when orders remain unfinished.

## AI and local extensions

Use the [desktop walkthrough](assistant.md#try-a-guided-example) for the guided exercise. Save your observations before closing the temporary workspace.

| Labs | Evidence to submit |
| --- | --- |
| [16–18 · Guided modeling](labs.md#guided-modeling) | Explain the final shipment time, verify a coordinate against the drawing and identify what a provider receives. |
| [19–20 · Evidence and optimization](labs.md#evidence-and-optimization) | Compare matched lead times and record the search budget, verification runs and feasibility of the target. |
| [24 · Assembly orders](production-planning.md) | Reconcile each SKU and compare unit fill with on-time, in-full delivery. |
| [21–23 · Custom rules and add-ons](labs.md#custom-rules-and-add-ons) | Measure wear and cleaning delays. Show how you tested and approved a copied rule in the second project. |
