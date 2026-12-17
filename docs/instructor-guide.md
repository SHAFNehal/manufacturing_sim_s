# Instructor Guide

The console report omits the inferred bottleneck. The interactive viewer can highlight it, and the printable assessment includes the ranking. Ask students to form a hypothesis before opening those tools. Inspect the underlying evidence with the following calls.

```python
result.bottleneck_analysis()
result.likely_bottleneck
result.export_instructor_results("instructor/expected_results/lab.json")
```

The analyzer combines utilization, average queue accumulation, and queue waiting rather than selecting only the most utilized Machine.

Student and instructor notebooks use the same fixed seed for instructional comparisons. Deterministic exercises should provide exact expected values; stochastic exercises should provide expected ranges, replication means, sample standard deviations, and 95% confidence intervals.

Before release, execute every notebook with Run All from a fresh environment. Confirm that it creates output directories, generates its data internally, completes the simulation, renders plots and animations, writes MP4/GIF/CSV outputs, and uses no hidden notebook state. Clear generated cell outputs before committing notebooks.

Instructor notebooks should retain completed scenario code, KPI expectations, a bottleneck interpretation, common mistakes, plots, and export steps. Machine-readable expected result files live under `instructor/expected_results/`.

## v1.0 Labs (Labs 10–12)

- **Lab 10 (`Lab_10_Industrial_Operations.ipynb`)**: Breakdowns (`FailureProfile`), sequence-dependent `setup_times`, `ShiftSchedule`, `warm_up`, `Conveyor`, `plot_gantt()`, and `export_html()`.
- **Lab 11 (`Lab_11_Spatial_Routing_and_Optimization.ipynb`)**: Obstacle-aware A* pathfinding (`distance_method="astar"`), `add_aisle()`, `ResourcePool` fleet dispatching, parallel `Experiment` sweeps, and derivative-free `Optimizer`.
- **Lab 12 (`Lab_12_ML_and_RL_Control.ipynb`)**: `DynamicRoute`, custom `Policy` hooks, `PlantEnv` (vector and GNN-ready graph observations, action masking), `.npz` transition export, and `env.render_html()`.

## Operations labs and reference checks

The [operations study](operations-study.md) explains each model assumption and formula. The course notebooks use seed 4380. Lab 15 also uses 4381–4384. The runnable example uses 42. Use the matching instructor notebook and JSON file for grading.

| Lab | Reference evidence | Discussion prompt |
| --- | --- | --- |
| 10 | The industrial line completes 43 units after warm-up. The WIP check gives about 10.246 units. | Hold setup time fixed and vary the CONWIP cap. Which delays change? |
| 11 | The six-candidate search selects two milling slots, round-robin dispatch and an AGV 1 speed near 8.41 ft/s. | Why can scheduled throughput tie while lead times differ? Distinguish the 1,200 s search from the 1,800 s replay. |
| 12 | With the instructor weights, 44 decisions give about 305.75 reward versus −13.05 for static A. | Students start with a different WIP penalty. Require identical weights within each policy comparison. |
| 13 | Five groups of three leave one unit. With two per cycle, all 16 ship on time and one preventive service occurs. | Why can a positive defect probability yield zero rejects in this run? |
| 14 | The second plug removes 33.34 vehicle-seconds of plug wait. Traffic wait rises from 61.51 to 93.47 vehicle-seconds. Mean lead time falls from 154.28 to 150.21 s. | Distinguish fleet totals from per-part means. Ask what installation cost would justify the gain. |
| 15 | Four minus two per cycle gives a mean lead-time difference of +2.80 s with a paired 95% interval of [−0.04, 5.63] s. The first four-unit run scores 10/10 at 16% OEE and about $5.05 per shipment. | The interval includes zero. Require a recommendation that acknowledges uncertainty and checks every seed. |

The Lab 15 model rubric awards six points for at least 14 shipments and four for unit cost at or below $8. Both the two-vehicle limit and zero unfinished parts are required. A failed requirement sets the run score to zero. Grade the student's engineering reasoning separately. The rubric evaluates a simulated run.

## Rebuild and check the course

Edit Labs 1–15 in `tools/generate_labs.py` and Labs 16–23 in `tools/generate_ai_labs.py`. Labs 13–15 embed the factory builder from `examples/operations_study.py`. Regenerate after editing that example. Both notebook generators rewrite their own sets and clear outputs. Save any student work separately first.

```sh
uv run python tools/generate_labs.py
uv run --extra ai python tools/generate_ai_labs.py
uv run python tools/generate_expected_results.py
uv run python tools/generate_api_reference.py
uv run python tools/verify_notebooks.py
uv run python tools/verify_notebooks.py --instructor
uv run mkdocs build --strict
```

For Labs 1–15, the measurement script runs the reference models and writes one JSON key per lab. Labs 7 and 8 retain a 20% teaching tolerance on headline values. The other keys store fixed-seed reference values. Compare floating-point results with rounding tolerance. The `study_evidence` field in Labs 13–15 records order, fleet or economic checks. Lab 15 also stores both replication summaries. Scenario intervals in the dashboard and paired differences in the notebook answer different questions.

## AI and local extensions

Use a fresh local kernel from `uv sync --extra ai`. Start with the [desktop guide](assistant.md). The examples use prepared responses and temporary projects. No API key is required. Grade the baseline, one controlled change and the conclusion supported by the measured difference. Labs 16–23 use seed 42 for the reference run. Check the final assertions in each instructor notebook.

Regenerate these notebooks with `python tools/generate_ai_labs.py`. The final cells check the reference results and explain how to interpret them. Instructor files are in the local repository.

- `Lab_16_Guided_Simulation.ipynb`
- `Lab_17_Sketch_Review.ipynb`
- `Lab_18_Model_Providers.ipynb`
- `Lab_19_Evidence.ipynb`
- `Lab_20_Optimization.ipynb`
- `Lab_21_Extension.ipynb`
- `Lab_22_Equipment_Rule.ipynb`
- `Lab_23_Reusable_Addons.ipynb`
