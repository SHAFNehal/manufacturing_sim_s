# Advanced Features

## Structured routing

`ConditionalRoute` chooses from a declarative Product/Part attribute. `ProbabilisticRoute` uses explicit probabilities. Optional `continuations` map each selected branch to its next component. `ReworkRoute` bounds loops with `max_reworks`; `ScrapRoute` terminates a Part and records its reason. These objects avoid arbitrary callback functions in normal configuration.

```python
grade_decision = ConditionalRoute(
    "grade",
    {"premium": premium_machine},
    default=standard_machine,
)
product = Product(
    "Priority Part",
    [source, grade_decision, premium_machine, standard_machine, sink],
    attributes={"grade": "premium"},
)
```

For a simple linear route, either list components or connect explicit edges:

```python
product = Product("A", [Route(source, machine), Route(machine, sink)])
```

## JSON configurations

```python
plant.save_config("outputs/configs/layout_a.json")
restored = Plant.load_config("outputs/configs/layout_a.json")
```

The schema retains component dimensions, distributions, assignments, Products, structured route decisions, and movement connections. Loaded plants are validated automatically.

## Event and Part histories

Use `plant.run(event_log=True)` to expose `result.event_log`. Event fields include timestamps, Part/Product IDs, event type, resource, locations, duration, and distance when relevant. Event logging is optional because large runs produce large tables. Per-Part history is always retained:

```python
result.part_history("Part-000042")
```

## Multiple Sources and Sinks

Products are inferred for a Source when their routes begin there. Assign `Source.products` or `Source.product_mix` explicitly for controlled mixes. Units Produced are available overall, by Product, and by Sink.

## Distance, A* pathfinding, and fleet dispatch

Set `distance_method="euclidean"` for straight-line travel or `distance_method="astar"` for obstacle-avoiding A* routing around stationary footprints (Manhattan remains the default). Use `plant.add_aisle(...)` to register explicit travel corridors and waypoints.

Group multiple vehicles or workers into a `ResourcePool(name, resources, dispatch_rule="nearest_idle" | "round_robin" | "least_utilized" | Policy)` and attach it to a connection via `plant.connect(origin, dest, pool=fleet)`. [Carriers](material-handling.md) support `capacity > 1` with `dwell_time`, and mobile resources can return to idle zones via `home_position` and `return_to_home_after`.

## Industrial DES operations

See [production machines](machines.md) for equipment profiles, loading, shared fixtures, shifts and repair crews.

- **Breakdowns**: Attach a `FailureProfile(mtbf=..., mttr=..., mode="busy_time" | "calendar_time", repair_worker=...)` to any `Machine`.
- **Sequence-dependent changeovers**: Pass `setup_times={("Product A", "Product B"): 120.0}` and an optional `setup_worker` to `Machine`.
- **Shift calendars & warm-up**: Attach a `ShiftSchedule(windows=[(0, 14_400), (16_200, 28_800)])` to a `Plant` or `Machine`, and pass `warm_up=3600.0` to `plant.run(...)` or `plant.run_replications(...)` to exclude transient start-up bias. Diagnose warm-up length with `replications.welch_plot()`.
- **Conveyors, Combiners, and Separators**: Model fixed-speed accumulating/non-accumulating `Conveyor` segments, kitting/assembly `Combiner` stations, and disassembly/batch-splitting `Separator` stations, as well as `plant.connect(..., direct=True)` handoffs.
- **Queue disciplines & pull control**: Set `Machine(queue_discipline="FIFO" | "LIFO" | "SPT" | "EDD" | "PRIORITY")`, cap plant-wide WIP with `Plant(..., conwip_limit=N)`, or add token-based `KanbanLoop` control via `plant.add_kanban(...)`.

## Experimentation, optimization, and interactive viewer

- **Parallel sweeps & optimization**: Use `Experiment(plant, factors, sampling="grid" | "lhs", replications=5, duration=3600, seed=42)` for factorial or Latin Hypercube sweeps, and `Optimizer(plant, parameters=[IntParam(...), FloatParam(...), ChoiceParam(...)], objective="throughput_scheduled")` for derivative-free simulation optimization. Compare paired CRN replications with `compare_replications(rep_a, rep_b)`.
- **Gantt & HTML5 Canvas viewer**: Inspect per-slot machine states with `result.plot_gantt()` or export an offline interactive 2D playback viewer (with a light default theme, dark and system options, scrubbing, pan/zoom, A* polylines, live KPIs, and inspector drawer) via `result.export_html("outputs/animations/run.html")` or `result.view()`.

## ML / AI / RL research layer

- **Custom policies & dynamic routing**: Use `DynamicRoute(candidates=[m1, m2], policy=...)` or a custom `Policy` callable on `ResourcePool` to control routing and dispatch at runtime.
- **Gymnasium-compatible `PlantEnv`**: Wrap any `Plant` in `PlantEnv(plant, mode="event" | "interval", obs_mode="vector" | "graph", reward_fn=RewardFunction(...), record_traces=True)` with `info["action_mask"]`, offline transition export (`env.export_transitions("trajectories.npz")`), and interactive rollout playback (`env.render_html("rollout.html")`). Install the optional extra with `uv sync --extra rl`.

## Orders, fleet constraints and reports

Assign an `Operations` object to `plant.operations`. The [operations study](operations-study.md) covers named production orders, replenishment, machine batches, service intervals, probabilistic inspection and the interactions with pull control. A strict batch minimum can strand the final group. Inspect `result.stalls` before accepting a throughput comparison.

**Traffic and AGV batteries default to enabled**, including in existing plants. Intersecting vehicle legs reserve a full path. A fixed charging station adds empty travel. Check `result.transporter_metrics` for traffic wait, charge time and plug wait. For a sensitivity run, copy the plant and disable one constraint at a time.

Use `record_traces=True` when constructing `PlantEnv` for HTML playback. For a normal run, expand **Explore run** in the viewer to filter products, follow a part, inspect queues and seek on the state strip. The heatmap measures distance. The bottleneck outline uses the entire observation window.

Use `export_comparison([group_a, group_b])` for synchronized replays and scenario intervals. Use `compare_replications(group_a, group_b)` for paired differences with matching seeds in identical order. Generate a printable report with `result.export_report(costs=Costs(), targets=[Target("unfinished", "==", 0)])`.

## Underlying SimPy objects

Advanced users can inspect the completed `result.simpy_environment` and the categorized `result.simpy_resources` mapping. Normal student models should continue to use `Plant`, components, and result tables instead of manipulating these objects directly.

## Framework defaults

Worker speed defaults to 4 ft/s, Forklift speed to 8 ft/s, and AGV speed to 6 ft/s. Forklifts and AGVs carry one unit per trip by default; all values can be overridden explicitly.
