# Work with AI projects in Python

Use a project to keep the draft, review history, saved runs and add-ons together. This walkthrough uses the prepared machining line. It needs no model, API key or network connection after setup.

From the project root, run `uv sync --locked --extra ai` and start `uv run --no-sync python`. Run the Python blocks in order in one session.

Drafts can also use [machine profiles](machines.md#desktop-ai-and-mcp) as component types. For example, a CNC draft uses `"type": "CNC"` and `"cuts": "drill:5,finish:3"`. MCP clients can discover the type list with `get_capabilities` and inspect the fields with `get_plant_schema`.

## Review a draft

```python
from manufacturing_sim_s.ai import Project
from manufacturing_sim_s.ai.sample import machining_draft

baseline = Project(machining_draft()).save()
print(baseline.name)
print(baseline.clarify())

baseline.edit({
    "components.mill.processing_time": 0.75,
    "components.mill.capacity": 1,
    "components.mill.position": [11, 4],
})
review = baseline.inspect()
print(review["issues"])
print(baseline.preview())
```

Open the printed PNG. The example uses meters and minutes for input. The preview shows feet and the simulator reports seconds. The mill takes 45 seconds per part. The ID `mill` stays the same when you rename the machine.

`clarify()` returns up to four questions. `inspect()` includes the full issue list. A ready draft can still contain estimates. Check those values, the travel assumptions and the assigned AGV before approving.

## Approve and run

```python
baseline.approve(review["revision"])
run = baseline.run(duration=600, seed=42, target=10)
print(run.units_produced)
print(baseline.ask("Where is the likely bottleneck?"))
print(baseline.root / "runs")
```

Expect **10 shipments**. The target grades the result and does not stop arrivals. The simulator drains work released before 600 seconds. Without an assistant, `ask()` returns the built-in bottleneck explanation and recorded evidence. A high relative score alone cannot establish that another machine is worth buying.

Each run has a separate directory with a summary, report and CSV files. Set `record_traces=False` to omit the replay. Pass `replications=3` to receive a replication group. Its report and replay use the first run, while `replications.csv` summarizes all runs.

## Interpret a run with a model

This step is optional. Install the `ai` extra and save a profile named `default` in [AI settings](assistant.md#connect-a-model). The selected provider receives metrics, equipment names, costs and any shipment target. To analyze the result from the preceding example without rerunning the plant, export a separate report.

```python
run.export_report("outputs/interpreted.html", analyst="default")
```

For automatic analysis on a new project run, pass a saved profile name or an `Assistant` instance. The example uses a separate project to preserve the baseline for the following comparison.

```python
review = baseline.scenario()
review.approve()
group = review.run(duration=600, seed=42, replications=3, target=10, analyst="default")
analysis = group.ai_analysis
if "error" in analysis:
    print(analysis["error"])
else:
    print(analysis["scope"])
    for section in analysis["sections"]:
        print(section["title"], section["text"])
        for ref in section["evidence"]:
            print(ref["label"], ref["value"])
```

The automatically saved report and run summary include the interpretation. Review [how to read the evidence](assistant.md#interpret-the-results) before acting on a recommendation.

## Compare a change

```python
from manufacturing_sim_s.ai import studies

alternative = baseline.scenario({"components.mill.capacity": 2})
print(alternative.preview())
print(alternative.inspect()["issues"])
```

After reviewing the second design, run both designs with the saved baseline settings and three matched seeds.

```python
alternative.approve()
comparison = studies.compare(
    alternative, baseline.name, baseline.revision, replications=3
)
lead = next(row for row in comparison["paired"]
            if row["metric"] == "average_lead_time")
print(lead)
print(alternative.root / "comparisons" / comparison["id"])
```

The paired difference is the alternative minus the baseline. A negative lead-time difference favors the alternative. If the interval includes zero, the runs do not establish a clear improvement. The original baseline results remain intact.

## Review an experiment budget

```python
from manufacturing_sim_s.ai import optimize

plan = {
    "objective": "average_lead_time",
    "direction": "minimize",
    "constraints": [["units_produced", ">=", 10]],
    "factors": {"components.mill.processing_time": [0.50, 0.75]},
    "replications": 3,
    "budget": 2,
}
proposal = optimize.review(baseline, plan)
print(proposal["designs"], proposal["max_runs"])
```

The budget counts designs. Two choices with three runs each require six simulations. Verification adds three more if a feasible choice exists. Review the proposed settings before running.

```python
study = optimize.run(baseline, proposal)
print(study["best"])
print(study["verification"])
```

For this line, the half-minute cycle reduces lead time. The best result refers to the combinations evaluated. A proposal that fails its fresh-seed check returns no verified winner. The search accepts up to five factors, 50 combinations and 2–10 replications per combination.

## Use a connected model

Configure a [provider profile](assistant.md#connect-a-model) first. The optional example below uses the saved profile named `default`. A remote profile sends the given description or drawing to the selected provider and may incur charges.

```python
from manufacturing_sim_s.ai import Assistant, Profile, Provider

ai = Assistant(adapter=Provider(Profile.load("default")))
project = ai.from_text("A receiving area feeds one mill and shipping. Ask for dimensions.")
print(project.clarify())
ai.revise(project, "The floor is 80 by 40 feet. The mill processes one part in 45 seconds.")
print(project.inspect()["issues"])
```

For a vision model, use `ai.from_image("layout.png")` instead of `from_text`. To ask about completed results, pass the assistant to `baseline.ask("Which delays matter most?", ai)`. The provider receives the question and recorded metrics. Check the evidence against the report.

## Reopen or share a project

Save the project ID printed by the first block. `Project.open(project_id)` restores the local draft and conversation. Review and approve again before running. A material edit or a change to enabled rules invalidates the reviewed revision.

In the browser, **Export project** creates a ZIP with structured inputs, run artifacts and [local add-on](addons.md) specifications. The original image and conversation are optional. The ZIP includes a `simulate.py` entry point for each completed run. Inspect scripts before running them and only use trusted sources.

**Open a project** imports a ZIP as a fresh draft. Review any included add-ons and reestablish local trust. Historical reports and comparisons remain in the ZIP. To continue with existing results on the same computer, select the original entry under **Saved projects**.
