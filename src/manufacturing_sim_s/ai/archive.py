"""Portable data only. Never execute scripts from an imported archive."""
import io
import json
import zipfile
from uuid import uuid4

from .draft import PlantDraft
from .project import Project
from .providers import save_json
from . import addons

SCRIPT = '''from pathlib import Path
import json
from manufacturing_sim_s import Plant
root = Path(__file__).resolve().parent
if (root / "addons.lock").exists():
    from manufacturing_sim_s.ai import Project, PlantDraft, addons
    p = Project(PlantDraft.load(root / "draft.json"))
    p.save()
    for name, pinned in addons.pins(root).items():
        spec = json.loads((root / "addons" / name / "addon.json").read_text())
        if addons.digest(spec) != pinned:
            raise ValueError("Add-on hash mismatch")
        info = addons.manage(p, "create", spec=spec)
        print(info)
        if input("Trust this rule? [y/N] ") != "y":
            raise SystemExit()
        addons.manage(p, "enable", name, approved_hash=pinned)
    p.approve()
    plant = addons.attach(p, p.draft.build())
else:
    plant = Plant.load_config(root / "plant.json")
settings = json.loads((root / "summary.json").read_text())["settings"]
n = settings.pop("replications")
result = plant.run(**settings) if n == 1 else plant.run_replications(n, **settings)
print(result.headline_metrics if n == 1 else result.summary)
'''


def export_project(project, drawing=False, conversation=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        state = {"draft": project.draft.to_dict(), "history": project.history if conversation else []}
        archive.writestr("project.json", json.dumps(state, indent=2))
        archive.writestr("addons.lock", json.dumps(addons.pins(project.root)))
        for name in addons.inventory(project)["project"]:
            spec = addons.read(project.root / "addons", name)
            archive.writestr(f"addons/{name}/addon.json", json.dumps(spec))
            archive.writestr(f"addons/{name}/extension.py", addons.source(spec))
        for name in ["layout.png", "geometry.json", "latest.json"] + (["drawing.png"] if drawing else []):
            file = project.root / name
            if file.is_file() and not file.is_symlink():
                archive.write(file, name)
        for pattern in ("studies/*.json", "comparisons/*/comparison.*", "comparisons/*/paired.csv",
                        "study.json", "baseline.json", "comparison.json"):
            for file in project.root.glob(pattern):
                if file.is_file() and not file.is_symlink() and file.suffix in {".json", ".csv", ".html"}:
                    archive.write(file, file.relative_to(project.root))
        for summary in project.root.glob("runs/*/summary.json"):
            folder = summary.parent
            archive.writestr(str(folder.relative_to(project.root).as_posix()) + "/simulate.py", SCRIPT)
            for file in folder.rglob("*"):
                if file.is_file() and not file.is_symlink() and file.suffix in {".html", ".json", ".csv", ".lock"}:
                    if file.name == "viewer.html":
                        from ..viewer import refresh_replay
                        archive.writestr(file.relative_to(project.root).as_posix(), refresh_replay(file))
                    else:
                        archive.write(file, file.relative_to(project.root))
    return buf.getvalue()


def import_project(raw):
    from .drawings import normalize
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if sum(f.file_size for f in archive.infolist()) > 200_000_000:
            raise ValueError("Project exceeds 200 MB.")
        data = json.loads(archive.read("project.json"))
        project = Project(PlantDraft(data["draft"]), "import-" + uuid4().hex[:10], data["history"])
        if not isinstance(data["history"], list) or not all(isinstance(x, str) for x in data["history"]):
            raise ValueError("Invalid conversation.")
        project.root.mkdir(parents=True)
        for filename in archive.namelist():
            if filename.startswith("addons/") and filename.endswith("/addon.json"):
                addons.write(project.root / "addons", json.loads(archive.read(filename)))
        if "addons.lock" in archive.namelist():
            lock = json.loads(archive.read("addons.lock"))
            for name, version in lock.items():
                if addons.digest(addons.read(project.root / "addons", name)) != version:
                    raise ValueError("Project add-on mismatch.")
            save_json(project.root / "addons.lock", lock)
        if "drawing.png" in archive.namelist():
            (project.root / "drawing.png").write_bytes(normalize(archive.read("drawing.png"))[0])
        if "geometry.json" in archive.namelist():
            save_json(project.root / "geometry.json", json.loads(archive.read("geometry.json")))
        return project.save()
