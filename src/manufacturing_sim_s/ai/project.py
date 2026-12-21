"""Shared, local project service for Python, MCP and the browser."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from .draft import PlantDraft
from .providers import HOME, identifier, save_json
from . import addons

PROJECTS = HOME / "projects"


def workspace(name):
    root = PROJECTS / identifier(name)
    if root.is_symlink():
        raise ValueError("Project links are not supported.")
    return root


class Project:
    def __init__(self, draft, name=None, history=None):
        self.name = identifier(name or "plant-" + uuid4().hex[:10])
        self.draft = draft
        self.history = history or []
        self._approval = None

    @property
    def root(self):
        return workspace(self.name)

    @property
    def revision(self):
        content = [self.draft.to_dict(), addons.pins(self.root)]
        return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()

    @classmethod
    def open(cls, name):
        state = json.loads((workspace(name) / "project.json").read_text(encoding="utf8"))
        return cls(PlantDraft(state["draft"]), name, state["history"])

    def save(self):
        save_json(self.root / "project.json", {"draft": self.draft.to_dict(), "history": self.history})
        return self

    def clarify(self):
        return self.draft.review().questions

    def inspect(self):
        review = self.draft.review()
        return {"name": self.name, "revision": self.revision, "draft": self.draft.to_dict(),
                "history": self.history, "ready": review.ready, "questions": review.questions,
                "issues": [asdict(issue) for issue in review.issues]}

    def edit(self, changes, source="supplied"):
        candidate = PlantDraft(self.draft.to_dict())
        for path, value in changes.items():
            candidate.update(path, value, source=source)
        geometry = self.root / "geometry.json"
        if geometry.exists() and {"plant.width", "plant.height"} & changes.keys():
            from .drawings import reconstruct
            payload = json.loads(geometry.read_text())
            data = candidate.to_dict()
            payload["boxes"] = {k: box for k, box in payload["boxes"].items() if k in data["components"]}
            for path, origin in data.get("provenance", {}).items():
                if path in changes or origin != "inferred":
                    continue
                parts = path.split(".")
                if (path in {"plant.width", "plant.height"} or
                        (len(parts) == 3 and parts[1] in payload["boxes"]
                         and parts[2] in ("position", "width", "depth"))):
                    candidate.update(path, None)
            if payload["boxes"]:
                payload["draft"] = candidate.to_dict()
                candidate = reconstruct(payload, payload["size"])
        self.draft = candidate
        self._approval = None
        return self.save()

    def preview(self):
        import matplotlib.pyplot as plt
        fig, _ = self.draft.preview()
        try:
            path = self.root / "layout.png"
            path.parent.mkdir(exist_ok=True, parents=True)
            fig.savefig(path, bbox_inches="tight")
            return path
        finally:
            plt.close(fig)

    def approve(self, revision=None):
        if revision is not None and revision != self.revision:
            raise ValueError("The model changed. Review the current version first.")
        self.draft.approve()
        self._approval = self.revision

    def ask(self, question, assistant=None):
        from .studies import explain
        return explain(self, question, assistant)

    def scenario(self, changes=None, name=None, request=None, assistant=None):
        from .studies import scenario
        return scenario(self, changes, name, request, assistant)

    def checked_plant(self, duration, seed, warm_up, replications):
        if self._approval != self.revision:
            raise ValueError("Approve the reviewed project before running.")
        if not 0 <= warm_up < duration <= 31 * 86400 or not 1 <= replications <= 50:
            raise ValueError("Check warm-up, duration (up to 31 days) and replication count (1–50).")
        if not isinstance(seed, int) or seed < 0 or type(replications) is not int:
            raise ValueError("Seed and replication count must be nonnegative integers.")
        plant = self.draft.build()
        if plant.production_plan:
            plant.production_plan.check_project_limits(duration)
        for component in plant.components:
            if getattr(component, "capacity", None) and component.capacity > 10000:
                raise ValueError("Capacity exceeds the project limit of 10000.")
            if hasattr(component, "arrivals") and duration * component.batch_size / component.arrivals.value > 100000:
                raise ValueError("Shorten the run to at most 100000 releases per source.")
        return plant

    def run(self, duration=28800, seed=42, warm_up=0, replications=1, record_traces=True, target=None,
            *, analyst=None, on_analysis=None):
        """Optionally interpret the completed run with an Assistant or saved profile name."""
        from .analyst import interpret, metrics
        from ..analysis import Target
        goals = [Target("units_produced", ">=", target)] if target is not None else []
        plant = self.checked_plant(duration, seed, warm_up, replications)
        settings = dict(duration=duration, seed=seed, warm_up=warm_up, record_traces=record_traces)
        run_dir = self.root / "runs" / uuid4().hex
        run_dir.mkdir(parents=True)
        self.draft.save(run_dir / "draft.json")
        if addons.pins(self.root):
            addons.attach(self, plant)
            for name in addons.pins(self.root):
                addons.write(run_dir / "addons", addons.read(self.root / "addons", name))
            save_json(run_dir / "addons.lock", addons.pins(self.root))
        else:
            plant.save_config(run_dir / "plant.json")
        result = (plant.run(**settings) if replications == 1 else
                  plant.run_replications(replications, **settings))
        first = result if replications == 1 else result.results[0]
        custom = {}
        for (hook, label), rule in getattr(plant, "extension_hooks", {}).items():
            if hook in {"metric", "report"}:
                custom[label] = rule(units=first.units_produced, elapsed=first.elapsed_time,
                                     lead=first.average_lead_time, wip=first.average_wip,
                                     travel=first.total_material_travel_distance)
        first.custom_metrics = custom
        first.export_report(run_dir / "report.html", targets=goals)
        if record_traces:
            first.export_html(run_dir / "viewer.html")
        first.export_csv(run_dir / "csv")
        if replications > 1:
            result.export_csv(run_dir / "replications.csv")
        summary = {"revision": self.revision, "run": run_dir.name, "target": target,
                   "settings": dict(settings, replications=replications),
                   **metrics(first, result if replications > 1 else None)}

        def publish():
            save_json(run_dir / "summary.json", summary)
            save_json(self.root / "latest.json", summary)

        # Commit the measured results before any optional, potentially slow model call.
        publish()
        if analyst is not None:
            if on_analysis is not None:
                on_analysis()
            summary["ai_analysis"] = interpret(summary, analyst)
            result.ai_analysis = first.ai_analysis = summary["ai_analysis"]
            report = first.export_report(run_dir / "analysis.tmp", targets=goals)
            report.replace(run_dir / "report.html")
            publish()
        return result
