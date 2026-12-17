# Create and reuse local add-ons

A mill may need a cleaning pause every fifth cycle. Try this rule on the [guided example](assistant.md#try-a-guided-example) before applying it to another project.

## Review a cleaning rule

1. Complete the prepared answers. Open **Add-ons** and select **Try furnace cleaning**.
2. Read the target, settings, source and tests. Cleaning takes 900 seconds every fifth completed slot cycle. With ten cycles, two services add 1,800 seconds of downtime.
3. If you accept the rule, check the trust box and select **Test and enable**. Run the reviewed model. Compare the report against a run with the rule disabled.
4. Open the rule and choose **Save to personal library**. In another project, copy the rule and review it again. The target ID must refer to the intended equipment in that project.

An AI profile can propose a rule from a description. Include the trigger, timing, worker requirements and expected results for at least two inputs. Request a new name for a revised rule. For a task outside the supported hooks, describe the required behavior to the library maintainer.

## Extension API 1

| Hook | Return value |
| --- | --- |
| processing | Seconds for the slot before worker adjustment |
| maintenance | Service seconds after a completed slot cycle, optionally reserving a worker |
| queue | Numeric rank with the lowest value served first |
| routing | Zero-based choice among a source's configured product routes |
| metric, report | Numeric measure from first-run units, elapsed time, lead time, WIP or travel |

Add-ons use numeric Python expressions with arithmetic, comparisons and conditional expressions. The runtime interprets a restricted syntax tree. It does not import a generated module, install packages or allow arbitrary Python calls. The displayed Python function is a readable rendering of the manifest. For developer-written processing hooks see [processing-time extensions](plant-drafts.md#processing-time-extensions).

```python
from manufacturing_sim_s.ai import Project, addons

p = Project.open("my_project")
spec = dict(name="cleaning", version=1, target="mill", hook="maintenance",
            description="Clean every fifth cycle", parameters={"interval": 5},
            expression="900 if cycles % interval == 0 else 0",
            tests=[{"inputs": {"cycles": 4}, "expected": 0},
                   {"inputs": {"cycles": 5}, "expected": 900}])
info = addons.manage(p, "create", spec=spec)
print(info)
```

Review the exact source before enabling the rule. Local approval pins its content hash. A changed or missing rule blocks execution. To remove one, disable it first. An exported ZIP carries the manifest and source without transferring trust. The personal library stays separate from the simulator package. Nothing is published upstream.
