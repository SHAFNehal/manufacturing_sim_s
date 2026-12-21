# Build custom add-ons

When a plant needs a rule the library does not include, create a local add-on. You can change how a machine processes parts, rank jobs in a queue, choose a route or calculate a custom metric. Keep the rule in one project or save it to your personal library for reuse. You do not need to change the simulator or contribute code upstream.

## Write a rule yourself or ask AI

Suppose your mill needs 15 minutes of cleaning after every fifth cycle.

- **Write it yourself.** Use the [Python example below](#extension-api-1) to define the trigger, duration and tests. The project tools are packaged in the `ai` extra. Install them with `uv sync --extra ai`. You can create, test and use rules offline without a model or API key.
- **Ask for a draft.** Connect a model in [AI settings](assistant.md#connect-a-model). Open **Add-ons**, describe the behavior and select **Propose rule**. For example, “Pause the mill for 900 seconds after every fifth cycle. Test that cycle four adds no delay and cycle five adds 900 seconds.”

Both approaches use the same rule format. Review the target machine, expression and tests before enabling a rule. You can try the prepared version in the [guided example](assistant.md#try-a-guided-example).

## Review a cleaning rule

1. Complete the prepared answers. Open **Add-ons** and select **Try furnace cleaning**.
2. Read the target, settings, source and tests. Cleaning takes 900 seconds every fifth completed slot cycle. With ten cycles, two services add 1,800 seconds of downtime.
3. If you accept the rule, check the trust box and select **Test and enable**. Run the reviewed model. Compare the report against a run with the rule disabled.
4. Open the rule and choose **Save to personal library**. In another project, copy the rule and review it again. The target ID must refer to the intended equipment in that project.

If a worker must perform the cleaning, specify that requirement when you design the rule. Give a revised rule a new name so you can compare it with the original.

## Extension API 1

| Hook | Return value |
| --- | --- |
| handling | Total pickup or drop-off seconds for a [carrier](material-handling.md) at this stop |
| processing | Seconds for the slot before worker adjustment |
| maintenance | Service seconds after a completed slot cycle, optionally reserving a worker |
| queue | Numeric rank with the lowest value served first |
| routing | Zero-based choice among a source's configured product routes |
| metric, report | Numeric measure from first-run units, elapsed time, lead time, WIP or travel |

Add-ons use numeric Python expressions with arithmetic, comparisons and conditional expressions. The runtime interprets a restricted syntax tree. It does not import a generated module, install packages or allow arbitrary Python calls. The displayed Python function is a readable rendering of the manifest. For developer-written processing hooks see [processing-time extensions](plant-drafts.md#processing-time-extensions).

```python
from manufacturing_sim_s.ai import Project, addons

from manufacturing_sim_s.ai.sample import machining_draft

p = Project(machining_draft()).edit({
    "components.mill.position": [11, 4],
    "components.mill.capacity": 1,
    "components.mill.processing_time": 0.75,
})
spec = dict(name="cleaning", version=1, target="mill", hook="maintenance",
            description="Clean every fifth cycle", parameters={"interval": 5},
            expression="900 if cycles % interval == 0 else 0",
            tests=[{"inputs": {"cycles": 4}, "expected": 0},
                   {"inputs": {"cycles": 5}, "expected": 900}])
info = addons.manage(p, "create", spec=spec)
print(info)
```

Review the printed source and tests. If you accept the rule, run the following block in the same Python session. The simulator tests the rule before enabling it.

```python
addons.manage(p, "enable", "cleaning", approved_hash=info["hash"])
p.approve()
result = p.run(duration=600, seed=42)
print(result.machine_metrics[["machine", "down_time"]])
```

Local approval pins the rule’s content hash. A changed or missing rule blocks execution. To remove one, disable it first. An exported ZIP carries the manifest and source without transferring trust. The personal library stays separate from the simulator package. Nothing is published upstream.
