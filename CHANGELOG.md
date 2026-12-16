# Changelog

All notable changes follow [Semantic Versioning](https://semver.org/).

## Unreleased

- Added orders, stock replenishment, batch processing, preventive maintenance and inspection.
- Enabled full-path traffic reservations and AGV charging by default for existing and new plants. Check prior baselines for timing changes.
- Added replay analytics, synchronized comparisons, costs, OEE, finite-window WIP checks and printable assessments.
- Updated Labs 10–12 and added paired Labs 13–15 with measured instructor references.

## [1.0.0] - 2026-12-15

### Added

- **Industrial DES modeling primitives**: `FailureProfile` (busy-time and calendar-time MTBF/MTTR breakdowns with optional maintenance `Worker`), sequence-dependent `Machine.setup_times`, `ShiftSchedule` calendars, `warm_up` period metric resets, `Conveyor`, `Combiner`, `Separator`, `direct=True` handoffs, queue disciplines (`FIFO`, `LIFO`, `SPT`, `EDD`, `PRIORITY`), `conwip_limit`, and `KanbanLoop` pull control.
- **Spatial pathfinding and fleet dispatch**: `NavGraph` cached A* obstacle-avoiding router (`distance_method="astar"`), `plant.add_aisle(...)`, `ResourcePool` dynamic dispatching (`nearest_idle`, `round_robin`, `least_utilized`, or custom `Policy`), multi-load `AGV` batching (`capacity > 1`, `dwell_time`), and idle `home_position` / `return_to_home_after` parking.
- **Experimentation, optimization, and analytics**: parallel `Experiment` parameter sweeps (`grid` and `lhs`), derivative-free `Optimizer` (`IntParam`, `FloatParam`, `ChoiceParam`, constraints), `result.plot_gantt()`, `ReplicationResult.welch_plot()`, and CRN paired-difference `compare_replications()`.
- **Self-contained interactive 2D HTML5 Canvas viewer**: `result.export_html()` and `result.view()` with flat system-aware light/dark theming, pan/zoom, timeline scrubbing, A* polyline animation, live KPI dashboard, click-to-inspect drawer, and policy decision callouts.
- **ML / AI / RL research layer**: `Policy` protocol, `DynamicRoute`, Gymnasium-compatible `PlantEnv` (`mode="event"` and `mode="interval"`), `ObservationBuilder` (`vector` and GNN-ready `graph` modes), `RewardFunction`, action masking, `.npz`/`.csv` transition export, `env.render_html()`, and optional `[rl]` extra (`gymnasium>=1.0`).
- **Step-able, headless-capable engine**: `SimulationEngine.start()`, `step_until()`, `step_next_event()`, `step_to_decision()`, `apply_decision()`, `state_snapshot()`, `record_traces=False` headless mode, and `np.random.SeedSequence` subsystem RNG streams.
- **New example and course labs**: `examples/smart_factory_v1.py` and paired student/instructor Labs 10–12 (Industrial Operations, Spatial Routing & Optimization, and ML/RL Control).

### Fixed

- Replaced single-flag route validation with full directed reachability traversal in `Plant._possible_edges()` so multi-decision routes validate every downstream edge.
- Made `Plant.connect(..., replace=True)` replace existing `(origin, destination)` connections instead of silently shadowing them.
- Replaced hold-and-wait `AllOf` multi-resource locks with deadlock-free atomic acquisition.
- Replaced single-string machine state tracking with monotonic per-slot timelines and exact state integration for `idle_time` and `starved_time`.
- Fixed `Source.products` single-string and weighted-dict handling across engine execution and JSON schema v2 serialization.
- Replaced hardcoded `1.96` in `ReplicationResult.summary` with exact Student's *t* 95% confidence intervals.
- Guarded empty-DataFrame crashes in `plot_machine_states()` and `spaghetti_diagram()`.

## [0.1.1] - 2026-08-22

### Fixed

- Made the scheduled arrival cutoff exclusive and recorded post-cutoff Machine `IDLE` states.
- Enabled declarative conditional routing through Product attributes and connected `Route` edges.
- Added scrap system time plus Product throughput and time-weighted WIP metrics.
- Moved plot and animation legends above the axes in centered single rows.
- Restored missing lab visualizations, variability comparisons, replication exports, and student-owned redesign work.
- Added a beginner-facing example for every generated public API entry.

### Documentation

- Added an end-to-end custom-layout example and progressive tutorials for footprints, clearance, routes, material handling, validation, analysis, and redesign.
- Made generated documentation links work when `site/index.html` is opened directly without a local web server.
- Adopted the documentation name "Manufacturing Simulator (Small)" and clarified its classroom-first scope, research adaptation requirements, and MIT License.
- Added the project logo to README and MkDocs branding and credited GPT-5.6-Sol for the documentation.
- Added automated GitHub Pages builds and deployment from the locked uv environment.

## [0.1.0] - 2026-08-22

### Added

- Initial educational manufacturing simulation framework.
- Physical plant, resources, routing, metrics, reporting, visualization, examples, labs, and documentation.
