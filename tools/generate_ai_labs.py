"""Generate paired AI labs with disposable projects, prepared answers and no inference calls."""
from pathlib import Path
import nbformat as nb

ROOT = Path(__file__).resolve().parents[1]

SETUP = '''import json
from pathlib import Path
from tempfile import TemporaryDirectory
from manufacturing_sim_s.ai import Assistant, PlantDraft, Project, Profile
from manufacturing_sim_s.ai import addons, project as workspace, studies, optimize
from manufacturing_sim_s.ai.sample import machining_draft

# Disposable workspace isolated from your own projects and personal add-ons.
lab = TemporaryDirectory()
workspace.PROJECTS = Path(lab.name) / "projects"
addons.LIBRARY = Path(lab.name) / "library"
draft = machining_draft()
print(draft.review().questions)
answers = {"components.mill.processing_time": .75, "components.mill.capacity": 1,
           "components.mill.position": [11, 4]}
project = Project(draft, "baseline").edit(answers)
project.approve()
result = project.run(duration=600, seed=42)
print(result.headline_metrics)
assert result.units_produced == 10'''

RULE = '''spec = dict(name="cleaning", version=1, hook="maintenance", target="mill",
            description="Clean the mill after each fifth cycle.", parameters={"interval": 5},
            expression="90 if cycles % interval == 0 else 0",
            tests=[{"inputs":{"cycles":4},"expected":0},{"inputs":{"cycles":5},"expected":90}])
info = addons.manage(project, "create", spec=spec)
print(info["source"], info["spec"]["tests"])'''

ENABLE = '''# This exercise approves only the fixed classroom rule printed above.
addons.manage(project, "enable", "cleaning", approved_hash=info["hash"])
project.approve()
cleaned = project.run(duration=600, seed=42)
print(cleaned.machine_metrics)
print("Seconds down", cleaned.machine_metrics.iloc[0]["down_time"])'''

LABS = [
    ("Guided_Simulation", "Run a simulation without code",
     "Open Try an example in the desktop app. Use prepared answers and set the shift to 0.25 hours. Review the footprint before approval.",
     '''short = project.run(duration=900, seed=42)
print(short.units_produced, short.elapsed_time)
print(project.root / "runs")''',
     "Why can a 15-minute shift take longer than 900 seconds to finish?",
     "assert short.units_produced == 15 and short.elapsed_time > 900",
     "The shift admits 15 brackets. Material released before cutoff still has to reach shipping. Compare elapsed and scheduled throughput."),
    ("Sketch_Review", "Recover geometry from a sketch",
     "Use the sample drawing in the desktop guide. Estimate the mill location and check it against the prepared pixel rectangles.",
     '''from manufacturing_sim_s.ai.drawings import reconstruct
data = project.draft.to_dict()
mill = data["components"]["mill"]
for key in ("position", "width", "depth"):
    mill.pop(key)
data.pop("provenance", None)
mapped = reconstruct({"draft":data, "floor":[60,60,660,300],
                      "boxes":{"mill":[280,180,340,220]}}, (720,360))
print(mapped.review().questions)
print(mapped.to_dict()["components"]["mill"])''',
     "How does an image y-coordinate of 220 become a lower-left coordinate of 4 m?",
     'assert mapped.to_dict()["components"]["mill"]["position"] == [11, 4]',
     "The drawing has 20 pixels per meter. Subtract the lower edge of the mill from the floor bottom, then divide by 20."),
    ("Model_Providers", "Compare local and commercial providers",
     "Use prepared responses for both profiles. Identify which information would leave the computer in a live session.",
     '''class Prepared:
    def complete(self, prompt, image):
        return json.dumps(project.draft.to_dict())

scores = []
for profile in [Profile("ollama","demo"), Profile("gemini","demo",offline=False)]:
    simulated = Assistant(adapter=Prepared()).from_text("Create the bracket line")
    simulated.approve()
    scores.append(simulated.run(600, seed=42).average_lead_time)
    print(profile.provider, profile.offline, scores[-1])''',
     "Does this exercise establish that the two vision models are equally accurate?",
     "assert scores[0] == scores[1]",
     "Both adapters receive the same prepared answer. Equality checks simulation reproducibility. Compare drawings against labeled reference layouts to measure recognition accuracy."),
    ("Evidence", "Investigate a bottleneck",
     "Ask for evidence, then change capacity in a separate design. Keep duration, seed and handling fixed.",
     '''print(project.ask("Where is the likely bottleneck?"))
trial = project.scenario({"components.mill.capacity":2})
trial.approve()
comparison = studies.compare(trial, project.name, project.revision)
lead = next(r for r in comparison["paired"] if r["metric"] == "average_lead_time")
print(lead)''',
     "Does a high relative bottleneck score guarantee useful capacity expansion?",
     'assert lead["baseline_mean"] > 0 and trial.name != project.name',
     "A single mill leads the relative ranking even when every arrival clears before the next. Inspect the paired difference before recommending investment."),
    ("Optimization", "Evaluate a bounded design search",
     "Test two processing times under a minimum shipment target. Record the full budget including verification.",
     '''plan = dict(objective="average_lead_time", direction="minimize",
            factors={"components.mill.processing_time":[.5,.75]},
            constraints=[["units_produced",">=",10]], replications=3, budget=2)
proposal = optimize.review(project, plan)
print(proposal)
study = optimize.run(project, proposal)
print(study["ranked"], study["verification"])''',
     "Change the minimum output to 11. What prevents a feasible solution?",
     'assert study["max_runs"] == 9 and study["best"]["components.mill.processing_time"] == .5',
     "The faster cycle reduces lead time. Only ten brackets arrive. Increasing processing speed cannot produce an eleventh shipment."),
    ("Extension", "Write a processing extension",
     "Apply a one percent wear increment per cycle and inspect a fresh run.",
     '''wear = project.scenario({"components.mill.tool_wear_rate":.01})
wear.approve()
worn = wear.run(600)
print([p.processing_time for p in worn.completed_parts])''',
     "What is the difference between the first cycle and the tenth?",
     "assert abs(worn.average_processing_time - 47.025) < .001",
     "Each increment is 0.45 seconds. Nine increments add 4.05 seconds. A second slot would have an independent counter."),
    ("Equipment_Rule", "Review a generated cleaning rule",
     "Inspect a prepared model response. Check the fourth and fifth cycles before enabling the local rule.",
     RULE + '\n' + ENABLE,
     "Does the cleaning rule change total downtime or total arrivals?",
     'assert cleaned.machine_metrics.iloc[0]["down_time"] == 180',
     "Two 90-second services add 180 seconds of downtime. The source still releases ten units during the scheduled window."),
    ("Reusable_Addons", "Share a rule between two projects",
     "Promote the classroom rule to the temporary personal library. Copy it into a separate project and verify that trust is local.",
     RULE + '\n' + ENABLE + '''
addons.manage(project, "install", "cleaning")
other = Project(PlantDraft(project.draft.to_dict()), "second").save()
copy = addons.manage(other, "copy", "cleaning")
print(addons.inventory(other))''',
     "What must happen before the second project uses the copied rule?",
     '''assert not addons.inventory(other)["enabled"] and info["hash"] == copy["hash"]
addons.manage(other, "enable", "cleaning", approved_hash=copy["hash"])
other.approve()
assert other.run(600).elapsed_time == cleaned.elapsed_time''',
     "Copying preserves the manifest hash. Review and enable the copy independently, then compare the seeded runs.")
]


def main():
    for number, (slug, title, task, code, question, check, answer) in enumerate(LABS, 16):
        for role in ("student", "instructor"):
            cells = [
                nb.v4.new_markdown_cell(f"# Lab {number} · {title}\n\n{task}\n\nUse a fresh kernel from a checkout with `uv sync --extra ai`. All responses are prepared. No provider key is needed. For the no-code activity use the desktop app, then run the cells to verify your observations."),
                nb.v4.new_code_cell(SETUP),
                nb.v4.new_markdown_cell("## Experiment\n\nKeep the reference run and change one assumption at a time."),
                nb.v4.new_code_cell(code),
                nb.v4.new_markdown_cell("## Interpret the result\n\n" + question + "\n\nSubmit one measured result, one limitation and your recommendation."),
            ]
            if role == "instructor":
                cells.extend([nb.v4.new_code_cell(check), nb.v4.new_markdown_cell("## Interpretation\n\n" + answer)])
            for i, cell in enumerate(cells):
                cell["id"] = f"lab-{number}-{role}-{i}"
            book = nb.v4.new_notebook(cells=cells)
            book.metadata.kernelspec = dict(name="python3", language="python", display_name="Python 3")
            nb.write(book, ROOT / "labs" / role / f"Lab_{number}_{slug}.ipynb")


if __name__ == "__main__":
    main()
