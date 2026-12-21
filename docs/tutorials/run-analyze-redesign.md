# Run, Analyze, and Redesign

Treat each simulation as a controlled experiment. Validate first, use a fixed seed when comparing alternatives, and change only the factors in your hypothesis.

## Establish a baseline

```python
print(plant.validate())
baseline = plant.run(duration=3_600, seed=42)
baseline.report()
```

Inspect the evidence behind the headline values:

```python
print(baseline.machine_metrics)
print(baseline.buffer_metrics)
print(baseline.transporter_metrics)
print(baseline.from_to_matrix)
```

Useful plots include:

```python
baseline.plot_wip(path="outputs/plots/baseline_wip.png")
baseline.plot_queue_lengths(path="outputs/plots/baseline_queues.png")
baseline.plot_utilization(path="outputs/plots/baseline_utilization.png")
baseline.plot_travel(path="outputs/plots/baseline_travel.png")
baseline.spaghetti_diagram(path="outputs/plots/baseline_flow.png")
```

Legends are centered above the axes in a single row so they do not cover the plotted data. Lead time includes waiting, movement, processing, blocking, and resource delays. Average WIP and occupancy are time-weighted rather than simple observation averages.

## Create an independent redesign

```python
redesign = plant.copy()
redesign.name = "Compact Assembly Line"

redesign.move(cutting, (30, 44))
redesign.move(wip, (55, 25))
redesign.move(assembly, (30, 10))

print(redesign.validate())
redesign.visualize(product="Bracket")
redesign_result = redesign.run(duration=3_600, seed=42)
```

Move all related components before validation. The baseline remains unchanged because `copy()` creates independent components, Products, and connections.

## Compare like with like

```python
from manufacturing_sim_s import compare

comparison = compare(baseline, redesign_result)
print(comparison.dataframe)
comparison.plot(
    metric="total_material_travel_distance",
    path="outputs/plots/layout_comparison.png",
)
comparison.export_csv("outputs/csv/layout_comparison.csv")
comparison.export_html("outputs/animations/layout_comparison.html")
print(redesign_result.stalls)
print(redesign_result.little_law())
```

Keep the duration, seed, arrivals, processing times, and handling assignments constant when layout is the only experimental factor. Explain both the KPI change and its engineering cause; shorter geometric distance may still perform poorly if a shared transporter is heavily utilized.

Open the HTML file to replay both layouts at the same simulation time. Investigate any unfinished parts before comparing costs. The WIP check includes parts still present when the event queue drains. See the [operations study](../operations-study.md) for the accounting window and a paired design experiment.

## Reproduce the homepage experiment

The [homepage slider](../index.md) uses the five stations in this tutorial. Hold the positions, vehicle speed and arrival rate constant. Give assembly a 65-second cycle instead of 80 seconds.

```python
from manufacturing_sim_s import Constant

faster = plant.copy()
faster.name = "Faster assembly"
station = next(c for c in faster.components if c.name == "Assembly")
station.processing_time = Constant(65)
trial = faster.run(duration=3_600, seed=42)
print(trial.units_produced, round(trial.average_lead_time / 60, 1))
print(compare(baseline, trial).export_html("outputs/animations/cycle_times.html"))
```

Both designs ship 48 brackets. Mean lead time falls from 22.9 to 15.6 minutes. This comparison measures one deterministic change. If timing varies, compare multiple runs before committing to a redesign.

## Account for randomness

For stochastic arrivals or processing times, use replications rather than one lucky seed:

```python
replications = redesign.run_replications(
    replications=10,
    duration=3_600,
    seed=100,
)
print(replications.summary)
replications.plot(metric="units_produced")
replications.export_csv("outputs/csv/redesign_replications.csv")
```

The summary reports the mean, sample standard deviation, and 95% confidence interval for standard KPIs.

## Save and restore the layout

```python
redesign.save_config("outputs/configs/compact_layout.json")
restored = Plant.load_config("outputs/configs/compact_layout.json")
print(restored.validate())
```

JSON preserves component dimensions, distributions, Products, routes, resource assignments, and movement connections. Generated plots, animations, CSVs, and configurations belong under `outputs/`.

At this point you can replace the tutorial's measurements, process sequence, timing, and material-handling resources with data from your own facility. Re-run the [finished-model checklist](index.md#finished-model-checklist) after each structural change.

Next, [compare machine tending](machine-tending.md) to test a staffing change while keeping the layout fixed.
