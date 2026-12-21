"""Single-user loopback application. All project operations require a launch token."""
import base64
import json
import io
from ..tables import COLUMNS, EDITOR_COLUMNS, read_table, write_table
from .draft import PlantDraft
from .schema import DRIVEN, FIELDS
from ..handling import VEHICLES
import secrets
import time
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from . import Assistant, Profile, Project, Provider, jobs
from .archive import export_project, import_project
from .project import PROJECTS
from .providers import HOME, identifier, local_models
from .sample import machining_draft
from ..exceptions import ManufacturingSimError

WEB = Path(__file__).with_name("web")


def describe(p):
    latest = p.root / "latest.json"
    saved = {key: json.loads((p.root / (key + ".json")).read_text())
             for key in ("baseline", "comparison", "study") if (p.root / (key + ".json")).exists()}
    return {**p.inspect(), **saved, "original": (p.root / "drawing.png").exists(),
            "latest": json.loads(latest.read_text()) if latest.exists() else None}


def assistant(data):
    return Assistant(adapter=Provider(Profile.load(data["profile"])))


def make_app(token, origin):
    import matplotlib
    matplotlib.use("Agg")
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        headers = request.headers
        if (headers.get("host") != origin.split("//")[1] or headers.get("origin", origin) != origin
                or (request.method != "GET" and headers.get("origin") != origin)
                or (request.url.path.startswith("/api/")
                    and not secrets.compare_digest(headers.get("authorization", ""), "Bearer " + token))):
            return Response(status_code=403)
        if request.method == "POST" and (not headers.get("content-length") or int(headers["content-length"]) > 48_000_000):
            return Response(status_code=413)
        try:
            response = await call_next(request)
        except (ManufacturingSimError, ValueError, TypeError, KeyError, OSError, RuntimeError) as exc:
            return JSONResponse({"error": str(exc)[:450]}, status_code=400)
        except Exception:
            return JSONResponse({"error": "Could not complete this operation. Check the file and settings."}, status_code=400)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; frame-src blob:; object-src 'none'; base-uri 'none'"
        return response

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    @app.get("/assets/{name}")
    def assets(name: str):
        if name == "logo.png":
            return FileResponse(WEB.parent.parent / "library_logo.png")
        if name in {"app.js", "editor.js", "style.css", "sketch.svg"}:
            return FileResponse(WEB / name)
        return Response(status_code=404)

    @app.get("/api/events/{job}")
    def events(job: str):
        def updates():
            while True:
                status = jobs.status(job)
                yield "data: " + json.dumps(status) + "\n\n"
                if status["state"] != "running":
                    return
                time.sleep(.5)
        return StreamingResponse(updates(), media_type="text/event-stream")

    @app.post("/api/{action}")
    def api(action: str, data: dict):
        if action == "home":
            files = sorted(PROJECTS.glob("*/project.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            titles = {}
            for file in files:
                try:
                    titles[file.parent.name] = json.loads(file.read_text(encoding="utf8"))["draft"].get("plant", {}).get("name")
                except (KeyError, OSError, ValueError):
                    titles[file.parent.name] = "Check project file"
            return {"projects": [f.parent.name for f in files], "titles": titles,
                    "equipment": FIELDS, "vehicles": list(VEHICLES), "driven": DRIVEN,
                    "profiles": {p.stem: asdict(Profile.load(p.stem)) for p in (HOME / "profiles").glob("*.json")}}
        if action == "detect":
            return local_models()
        if action == "profile":
            profile = Profile(**data["settings"])
            result = Provider(profile, token=data["key"] or None).check()
            from dataclasses import replace
            profile = replace(profile, vision=profile.vision and result["vision"],
                              tools=result["tools"], structured=result["structured"])
            profile.save(data["profile"], data["key"])
            result["vision"] = profile.vision
            return result
        if action == "columns":
            return COLUMNS
        if action == "table":
            key = data["table"]
            if key not in EDITOR_COLUMNS:
                raise ValueError("Unknown production table")
            if "csv" in data:
                return {"rows": read_table(key, io.StringIO(data["csv"].lstrip("\ufeff")))}
            stream = io.StringIO()
            write_table(key, data["rows"], stream)
            return Response(stream.getvalue(), media_type="text/csv")
        if action == "manual":
            draft = PlantDraft(data["draft"])
            if data.get("name"):
                project = Project.open(data["name"])
                if data["revision"] != project.revision:
                    raise ValueError("Reopen the latest revision before editing.")
                project.draft = draft
            else:
                project = Project(draft)
            review = project.inspect()
            if data.get("preview"):
                return review
            if not review["ready"]:
                raise ValueError(review["questions"][0])
            project.history.append("Edited in the local plant editor")
            return describe(project.save())
        if action == "demo":
            project = Project(machining_draft())
            project.history.append("Guided example · prepared answers, no connected model")
            return describe(project.save())
        if action == "import":
            return describe(import_project(base64.b64decode(data["file"], validate=True)))
        if action == "create":
            ai = assistant(data)
            return describe(ai.from_image(base64.b64decode(data["file"], validate=True), instructions=data["text"])
                            if data.get("file") else ai.from_text(data["text"]))
        if action == "cancel":
            return jobs.status(data["job"], True)
        p = Project.open(data["name"])
        if action == "open":
            return describe(p)
        if data["revision"] != p.revision:
            raise ValueError("This draft changed. Reopen the saved project before continuing.")
        if action == "addon":
            from . import addons
            op = data["op"]
            if op == "export":
                return Response(addons.package(p, data["addon"]), media_type="application/zip")
            if op == "import":
                return addons.unpack(p, base64.b64decode(data["file"], validate=True))
            if op == "generate":
                spec = addons.generate(assistant(data), p, data["request"])
                return spec if "advice" in spec else addons.manage(p, "create", spec=spec)
            return addons.manage(p, op, data.get("addon", ""), data.get("spec"), data.get("hash"))
        if action == "edit":
            return describe(p.edit(data["changes"]))
        if action == "plan":
            from .optimize import propose, review
            return (propose(p, assistant(data), data["text"]) if data.get("text")
                    else review(p, data["plan"]))
        if action == "question":
            return p.ask(data["text"], assistant(data) if data.get("profile") else None)
        if action == "scenario":
            return describe(p.scenario(data.get("changes"), request=data.get("request"),
                                       assistant=assistant(data) if data.get("request") else None))
        if action == "comparison":
            return FileResponse(p.root / "comparisons" / identifier(describe(p)["comparison"]["id"]) / "comparison.html")
        if action == "chat":
            return describe(assistant(data).revise(p, data["text"]))
        if action == "preview":
            return FileResponse(p.preview())
        if action == "drawing":
            return FileResponse(p.root / "drawing.png")
        if action == "run":
            settings = dict(data["settings"])
            settings.pop("analyst", None)
            if data.get("analyze") is True:
                settings["analyst"] = identifier(data["profile"])
            return {"job": jobs.start(p.name, p.revision, settings, data["timeout"])}
        if action == "file":
            name = data["file"]
            if name not in {"report.html", "viewer.html", "summary.json", "plant.json"}:
                raise ValueError("Unknown artifact.")
            run = identifier(describe(p)["latest"]["run"])
            path = p.root / "runs" / run / name
            if name == "viewer.html":
                from ..viewer import refresh_replay
                return Response(refresh_replay(path), media_type="text/html")
            return FileResponse(path)
        if action == "export":
            raw = export_project(p, data.get("drawing", False), data.get("conversation", False))
            return Response(raw, media_type="application/zip")
        raise ValueError("Unknown action.")

    return app
