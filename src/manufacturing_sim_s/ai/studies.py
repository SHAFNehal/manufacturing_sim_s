"""Explain recorded evidence and compare independent, matched design alternatives."""
import json
from uuid import uuid4

from ..dashboard import export_comparison
from ..results import compare_replications
from . import addons, analyst
from .draft import PlantDraft
from .project import Project
from .providers import save_json


def latest(project):
    path = project.root / "latest.json"
    if not path.exists():
        raise ValueError("Run a baseline first.")
    data = json.loads(path.read_text())
    if project.revision != data["revision"]:
        raise ValueError("Run the current revision first.")
    return data


def explain(project, question, ai=None):
    snapshot = latest(project)
    evidence = analyst.evidence(snapshot)
    selected = [key for key in evidence if key.startswith("bottlenecks.0.") or key in ("Units Produced", "Average Lead Time")]
    explanation = "The highest bottleneck score combines relative utilization, queue length and wait time."
    if ai:
        prompt = ("Answer using only this simulation evidence. Return JSON with explanation (qualitative text, "
                  "no numeric claims) and evidence (list of exact keys supporting the answer). "
                  "Differentiate first run and replicated statistics. " + json.dumps(evidence, allow_nan=False)
                  + "\nQuestion: " + question)

        def response(data):
            keys = data["evidence"]
            if not keys or not all(k in evidence for k in keys) or any(c.isdigit() for c in data["explanation"]):
                raise ValueError("Use only exact keys and qualitative text without digits.")
            return data["explanation"], keys

        explanation, selected = ai.generate(prompt, response)
    answer = {"explanation": explanation, "evidence": {key: evidence[key] for key in selected},
              "run": snapshot["run"]}
    project.history.extend([question, json.dumps(answer, ensure_ascii=False)])
    project.save()
    return answer


def scenario(project, changes=None, name=None, request=None, ai=None):
    clone = Project(PlantDraft(project.draft.to_dict()), name or "design-" + uuid4().hex[:10])
    clone.root.mkdir(parents=True, exist_ok=False)
    for addon, pinned in addons.pins(project.root).items():
        item = addons.read(project.root / "addons", addon)
        if not addons.trust_path(project, addon).exists() or addons.trust_path(project, addon).read_text() != pinned:
            raise ValueError("Review baseline add-ons first.")
        addons.manage(clone, "create", spec=item)
        addons.manage(clone, "enable", addon, approved_hash=pinned)
    if request:
        ai.revise(clone, request)
    else:
        clone.edit(changes or {})
    save_json(clone.root / "baseline.json", {"name": project.name, "revision": project.revision})
    return clone


def compare(project, baseline_name, baseline_revision, replications=3):
    baseline = Project.open(baseline_name)
    base = latest(baseline)
    if baseline.revision != baseline_revision or baseline.name == project.name:
        raise ValueError("Recheck the baseline and alternative.")
    settings = {**base["settings"], "replications": replications, "record_traces": True}
    if replications < 2:
        raise ValueError("Use two or more matched runs.")
    baseline.approve(baseline_revision)
    # Run both without replacing the baseline's saved results.
    groups = []
    for p in (baseline, project):
        plant = addons.attach(p, p.checked_plant(**{k: settings[k] for k in
                              ("duration", "seed", "warm_up", "replications")}))
        plant.name = p.name
        groups.append(plant.run_replications(**settings))
    comparison = compare_replications(*groups)
    path = project.root / "comparisons" / uuid4().hex
    path.mkdir(parents=True)
    export_comparison(groups, path / "comparison.html")
    comparison.to_csv(path / "paired.csv", index=False)
    data = {"baseline": baseline.name, "baseline_revision": baseline_revision, "revision": project.revision,
            "settings": settings, "id": path.name, "paired": json.loads(comparison.to_json(orient="records"))}
    save_json(path / "comparison.json", data)
    save_json(project.root / "comparison.json", data)
    return data
