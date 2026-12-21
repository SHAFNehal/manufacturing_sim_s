---
description: Plan a manufacturing lab, check reference results, discuss engineering decisions and rebuild the course notebooks.
---

# Instructor guide

Pair each [student exercise](labs.md) with its solution in `labs/instructor/`. The lab numbers follow the same sequence in both collections. Use [the student checklist](student-guide.md#what-to-submit) to set expectations before the first run.

## Plan a session

1. **Predict.** Ask students where parts will wait and which measurement would challenge their prediction.
2. **Run.** Keep the reference seed and duration fixed. Have students change one factor and record the difference.
3. **Discuss.** Ask students to defend a recommendation using utilization, queue length and waiting time. The console leaves the bottleneck open for discussion. Show the replay outline or printable ranking after students explain their reasoning.

```python
result.bottleneck_analysis()
result.likely_bottleneck
result.export_instructor_results("instructor/expected_results/lab.json")
```

## Assess the fundamentals

| Labs | Look for | Ask the class |
| --- | --- | --- |
| [01–03 · Foundations](labs.md#foundations) | Compare processing time, worker availability and parallel capacity against the same arrival stream. | Why might a second machine stay idle? |
| [04–06 · Layout and handling](labs.md#layout-and-material-handling) | Check the from-to matrix, loaded and empty travel, and units shipped. | Did a shorter route shift waiting to the forklift driver? |
| [07–09 · Experiments and design](labs.md#experiments-and-design) | Require a reproducible baseline, a matched alternative and evidence across replications. | Does the redesign benefit both products? |

Use exact reference values for deterministic cases. For stochastic work, ask for the mean, sample standard deviation and 95% confidence interval. Grade the reasoning separately from the model score.

## Advanced simulation

Use the [advanced exercises](labs.md#advanced-simulation) to connect operating rules to outcomes. The [feature guide](advanced-features.md) explains the APIs.

- **10 · Industrial operations.** Trace a failure, changeover and shift break on the Gantt chart. Compare work limits after warm-up. In the [tending exercise](tutorials/machine-tending.md), ask why a shared jig restores the 20-second finish even though operator labor remains four seconds.
- **11 · Fleet optimization.** Trace an A* route around equipment. Compare dispatch rules and explain which settings the optimizer explored.
- **12 · Policy control.** Inspect the available actions in `PlantEnv`. Compare routing policies under the same reward weights and review an exported transition.

## Operations labs and reference checks

Use seed **4380** for the reference checks below. Lab 15 uses five matched seeds through **4384**. The [standalone oven study](operations-study.md) uses seed **42**.

| Lab | Reference evidence | Discussion prompt |
| --- | --- | --- |
| 10 | The industrial line completes 43 units after warm-up. Average WIP is 10.478 units and mean lead time is 718.54 seconds. | Hold setup time fixed and vary the CONWIP cap. Which delays change? |
| 11 | The six-candidate search selects two milling slots, round-robin dispatch and an AGV 1 speed near 8.41 ft/s. | Why can scheduled throughput tie while lead times differ? Distinguish the 1,200 s search from the 1,800 s replay. |
| 12 | With the instructor weights, 44 decisions give about 305.75 reward versus −13.05 for static A. | Students start with a different WIP penalty. Require identical weights within each policy comparison. |
| 13 | Five groups of three leave one unit. With two per cycle, all 16 ship on time and one preventive service occurs. | Why can a positive defect probability yield zero rejects in this run? |
| 14 | The second plug removes 33.34 vehicle-seconds of plug wait. Traffic wait rises from 61.51 to 93.47 vehicle-seconds. Mean lead time falls from 154.28 to 150.21 s. | Distinguish fleet totals from per-part means. Ask what installation cost would justify the gain. |
| 15 | Four minus two per cycle gives a mean lead-time difference of +2.80 s with a paired 95% interval of [−0.04, 5.63] s. The first four-unit run scores 10/10 at 16% OEE and about $5.05 per shipment. | The interval includes zero. Require a recommendation that acknowledges uncertainty and checks every seed. |

The Lab 15 model rubric awards six points for at least 14 shipments and four for unit cost at or below $8. Both the two-vehicle limit and zero unfinished parts are required. A failed requirement sets the run score to zero. Grade the student's engineering reasoning separately. The rubric evaluates a simulated run.

## AI and local extensions

Run `uv sync --extra ai` and start a fresh local kernel. The exercises use prepared responses, temporary projects and seed **42**. Use the final assertions in each instructor notebook to check the results.

| Labs | Reference evidence | Discussion prompt |
| --- | --- | --- |
| [16–18 · Guided modeling](labs.md#guided-modeling) | The short shift ships 15 brackets. The mill starts 11 m from the left and 4 m from the bottom. Both provider fixtures return the same draft. | What can identical seeded results tell us about drawing recognition? |
| [19–20 · Evidence and optimization](labs.md#evidence-and-optimization) | Compare the paired lead times. The search allows nine runs including verification. Only ten parts arrive. | Can the fastest cycle meet a target of eleven shipments? |
| [24 · Assembly orders](production-planning.md) | 109 of 112 ship. Two of three orders are on time and complete. | Why do three rejects affect one entire order? |
| [21–23 · Custom rules and add-ons](labs.md#custom-rules-and-add-ons) | The tenth cycle takes 4.05 seconds longer than the first. Two cleaning stops add 180 seconds. Copying a rule preserves its hash. | Why does the second project still need separate approval? |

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

Before distributing notebooks, run both collections from fresh kernels. Check that each notebook creates its own data and output directories and produces the requested plots, replays and export files. Keep solutions and interpretation notes in the instructor copies. Clear generated cell outputs before committing.
