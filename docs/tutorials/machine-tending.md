# Can one operator tend two spindles?

Two brackets arrive together. Each needs one second to load, five seconds to drill, three seconds to finish and one second to unload. Can one operator complete both brackets in less than 20 seconds?

[Download the complete example](../examples/operator_tending.py). Run the following steps from the repository root with the project environment active.

## 1. Identify the work that needs an operator

Open the example and find the station definition. Its two slots represent independent spindles. Both share Lee, who starts at the station center. Direct handoffs remove travel from the experiment.

```python
from manufacturing_sim_s import CNC, MachineCycle

equipment = CNC(cuts="drill:5,finish:3")
cycle = MachineCycle(load_time=1, unload_time=1, unattended=True)
```

The machine uses `processing_time=0` because the two cuts already account for eight seconds. Entering eight again would double the processing time. The model assumes automatic tool changes with no delay.

## 2. Change one assignment

Run the script to compare three cases.

```bash
uv run python examples/operator_tending.py
```

| Case | Last shipment | Operator labor | Total cutting time |
| --- | ---: | ---: | ---: |
| Lee stays at the spindle | 20 s | 20 s | 16 s |
| Lee leaves during cutting | 11 s | 4 s | 16 s |
| Both spindles share one fixture | 20 s | 4 s | 16 s |

All three cases ship two brackets. The last shipment time shows the difference that the shipment count hides.

## 3. Trace the overlap

Start Python at the repository root with `uv run python`. Inspect the second run and keep this session open for step 4.

```python
from examples.operator_tending import run_cell

run = run_cell(True)
print(run.machine_phases[["slot", "phase", "start", "end"]])
print(run.worker_metrics[["worker", "operating_machine_time"]])
```

Lee loads slot 0 from second 0 to 1 and slot 1 from 1 to 2. The spindles cut from 1 to 9 and 2 to 10. Lee unloads the finished brackets from 9 to 10 and 10 to 11. Adding the two eight-second cutting intervals gives 16 slot-seconds even though they overlap.

## 4. Find the new constraint

```python
shared = run_cell(True, fixture="Jig")
print(shared.machine_phases.query("phase == 'shared resource wait'"))
```

The first slot holds the jig through unloading. The second waits until second 10. A second operator could not remove that wait. Try changing the loading time in the script, predict the last shipment and check your prediction.

For a larger experiment, follow the [machine guide](../machines.md) to add tool replacement, maintenance, inspection and packing. [Lab 10](../labs/student/Lab_10_Industrial_Operations.ipynb) includes this exercise alongside shifts, failures and work limits.
