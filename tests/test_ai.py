"""Provider contracts and end-to-end tools use local fixtures only."""
import json

import httpx
import pytest

from manufacturing_sim_s.ai import Assistant, Profile, Provider
from manufacturing_sim_s.ai import project as projects


@pytest.fixture
def line(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "PROJECTS", tmp_path)
    return {"draft_version": 1, "plant": {"name": "Line", "width": 80, "height": 40},
            "components": {
                "a": {"type": "Source", "position": [1, 2], "width": 3, "depth": 3, "arrivals": 10},
                "b": {"type": "Machine", "position": [21, 2], "width": 3, "depth": 3, "processing_time": 12},
                "c": {"type": "Sink", "position": [41, 2], "width": 3, "depth": 3}},
            "connections": {"a>b": "direct", "b>c": "direct"}, "products": {"Plate": ["a", "b", "c"]}}


def test_provider_contracts_and_privacy(line):
    with pytest.raises(ValueError, match="Offline"):
        Profile("openai", "model")
    text = json.dumps(line)
    responses = {
        "openai": {"choices": [{"message": {"content": text}}]},
        "ollama": {"message": {"content": text}},
        "anthropic": {"content": [{"type": "text", "text": text}]},
        "gemini": {"candidates": [{"content": {"parts": [{"text": text}]}}]},
    }
    for kind, response in responses.items():
        def send(request):
            assert b"draft_version" in request.content and b"secret" not in request.content
            return httpx.Response(200, json=response)
        adapter = Provider(Profile(kind, "model", offline=kind == "ollama"),
                           token="secret", transport=httpx.MockTransport(send))
        project = Assistant(adapter=adapter).from_text("Make a line", name=kind)
        assert "secret" not in (project.root / "project.json").read_text(encoding="utf-8")
        project.approve()
        assert project.run(60).units_produced == 6


def test_mcp_review_and_run(line):
    from manufacturing_sim_s.ai import mcp_server as api
    review = api.create_draft("line", line)
    new = api.update_draft("line", {"components.b.processing_time": 5})
    assert new["ready"] and api.preview_layout("line").endswith(".png")
    with pytest.raises(ValueError, match="changed"):
        api.run_simulation("line", review["revision"], 60)
    assert api.run_simulation("line", new["revision"], 60)["headline"][0]["value"] == 6
    with pytest.raises(ValueError):
        api.review_draft("../private")


def test_drawing_scale_recovery_and_corrections(line):
    from io import BytesIO
    from PIL import Image

    image = BytesIO()
    Image.new("RGB", (800, 400), "white").save(image, "PNG")
    del line["plant"]["width"], line["plant"]["height"]
    line["components"]["b"] = {"type": "Machine", "processing_time": 5}
    replies = iter(["bad", json.dumps({"draft": line, "floor": [0, 0, 800, 400],
                                      "boxes": {"b": [210, 350, 240, 380]}}),
                    '{"components.b.name":"Mill"}'])

    class Vision:
        def complete(self, prompt, image):
            return next(replies)

    ai = Assistant(adapter=Vision())
    with pytest.raises(ValueError, match="readable"):
        ai.from_image(b"bad")
    project = ai.from_image(image.getvalue())
    assert not project.draft.review().ready
    project.edit({"plant.width": 80})
    assert project.draft.to_dict()["components"]["b"]["position"] == [21, 2]
    ai.revise(project, "Rename b to Mill")
    loaded = projects.Project.open(project.name)
    assert loaded.draft.review().ready
    assert loaded.draft.to_dict()["components"]["b"]["name"] == "Mill"


def test_browser_demo_and_recovery(line):
    from fastapi.testclient import TestClient
    from manufacturing_sim_s.ai.webapp import make_app
    origin = "http://127.0.0.1:8911"
    client = TestClient(make_app("token", origin), base_url=origin)
    assert client.post("/api/demo", json={}).status_code == 403
    client.headers.update({"Authorization": "Bearer token", "Origin": origin})
    assert client.post("/api/demo", headers={"Origin": "https://example.org"}, json={}).status_code == 403
    p = client.post("/api/demo", json={}).json()
    assert not p["ready"]
    def post(action, **data):
        return client.post("/api/" + action, json={"name": p["name"], "revision": p["revision"], **data})
    p = post("edit", changes={"components.mill.processing_time": .75}).json()
    assert post("preview").content.startswith(b"\x89PNG")
    job = post("run", settings={"duration": 600}, timeout=45).json()["job"]
    events = client.get("/api/events/" + job).text
    assert '"state": "done"' in events, events
    latest = post("open").json()["latest"]
    assert latest["headline"][0]["value"] == 10
    path = projects.workspace(p["name"]) / "runs" / latest["run"] / "viewer.html"
    current = path.read_text(encoding="utf-8")
    assert "data:image/png" in current and "sh * 0.12" not in current
    old = current.replace("// Label", "ctx.fillRect(sx, sy, sw, sh * 0.12);")
    assert old != current
    path.write_text(old, encoding="utf-8")
    assert post("file", file="viewer.html").text == current
    import base64
    import io
    import zipfile
    archive = post("export").content
    with zipfile.ZipFile(io.BytesIO(archive)) as contents:
        assert contents.read(f"runs/{latest['run']}/viewer.html").decode() == current
    assert path.read_text(encoding="utf-8") == old
    assert post("import", file=base64.b64encode(archive).decode()).json()["history"] == []


def test_local_rule_trust_reuse_and_tampering(line, monkeypatch, tmp_path):
    from manufacturing_sim_s.ai import Project, PlantDraft, addons
    from manufacturing_sim_s.ai.archive import export_project, import_project
    monkeypatch.setattr(addons, "LIBRARY", tmp_path / "library")
    p = Project(PlantDraft(line), "one").save()
    spec = dict(name="clean", version=1, target="b", hook="maintenance",
                description="Stop every second cycle", expression="20 if cycles % 2 == 0 else 0",
                tests=[dict(inputs={"cycles": 2}, expected=20)])
    with pytest.raises(ValueError):
        addons.validate(dict(spec, expression="open('file')"))
    info = addons.manage(p, "create", spec=spec)
    with pytest.raises(ValueError, match="trust"):
        addons.manage(p, "enable", "clean")
    addons.manage(p, "enable", "clean", approved_hash=info["hash"])
    p.approve()
    assert p.run(60).elapsed_time == 132
    addons.manage(p, "install", "clean")
    second = Project(PlantDraft(line), "two").save()
    addons.manage(second, "copy", "clean")
    addons.manage(second, "enable", "clean", approved_hash=info["hash"])
    second.approve()
    assert second.run(60).elapsed_time == 132
    restored = import_project(export_project(p))
    restored.approve()
    with pytest.raises(ValueError, match="trust"):
        restored.run(60)
    (p.root / "addons/clean/extension.py").write_text("changed")
    with pytest.raises(ValueError, match="differs"):
        p.run(60)
    addons.manage(p, "disable", "clean")
    p.approve()
    assert p.run(60).elapsed_time == 72


def test_scenario_preserves_baseline_and_reports_paired_evidence(line):
    from manufacturing_sim_s.ai import Project, PlantDraft, studies
    p = Project(PlantDraft(line), "baseline").save()
    p.approve()
    p.run(120)
    original = studies.latest(p)
    assert p.ask("Bottleneck?")["evidence"]["bottlenecks.0.machine"] == "b"
    trial = p.scenario({"components.b.capacity": 2})
    trial.approve()
    report = studies.compare(trial, p.name, p.revision, 3)
    assert studies.latest(p) == original
    assert any(row["metric"] == "average_lead_time" and row["ci_95_high"] < 0 for row in report["paired"])


def test_optimization_budget_feasibility_and_verification(line):
    from manufacturing_sim_s.ai import Project, PlantDraft, optimize
    p = Project(PlantDraft(line), "study").save()
    p.approve()
    p.run(120)
    plan = {"objective": "average_lead_time", "direction": "minimize",
            "constraints": [["units_produced", ">=", 10]], "factors": {"components.b.capacity": [1, 2]},
            "replications": 3, "budget": 2}
    with pytest.raises(ValueError, match="budget"):
        optimize.review(p, dict(plan, budget=1))
    proposal = optimize.review(p, plan)
    report = optimize.run(p, proposal)
    assert report["best"] == {"components.b.capacity": 2}
    assert report["verification"]["first_seed"] == 45
    assert proposal["max_runs"] == 9
    plan["constraints"][0][2] = 100
    assert optimize.run(p, optimize.review(p, plan))["best"] is None


def test_schedule_target_and_provider_rule_review(line):
    from manufacturing_sim_s import Plant
    from manufacturing_sim_s.ai import Project, PlantDraft, addons
    p = Project(PlantDraft(line), "shifts").edit({"plant.daily_hours": 8, "plant.conwip_limit": 2})
    p.approve()
    p.run(duration=120, target=5)
    directory = next((p.root / "runs").iterdir())
    restored = Plant.load_config(directory / "plant.json")
    assert restored.shift_schedule.windows == [(0, 28800)]
    assert "Assessment" in (directory / "report.html").read_text(encoding="utf-8")

    class Prepared:
        def complete(self, prompt, image):
            return json.dumps(dict(name="slow", version=1, hook="processing", target="b",
                              description="Double the cycle time", expression="base * 2",
                              tests=[dict(inputs={"base": 12}, expected=24)]))

    spec = addons.generate(Assistant(adapter=Prepared()), p, "Double processing time")
    assert addons.verify(spec)(base=12) == 24
    assert not addons.pins(p.root)


def test_compatible_endpoint_probes_and_redirect_refusal():
    calls = []

    def server(request):
        calls.append(request.url.path)
        body = json.loads(request.content)
        if "tools" in body:
            message = {"tool_calls": [{"function": {"name": "check"}}]}
        elif "response_format" in body:
            message = {"content": '{"ok":true}'}
        else:
            assert "data:image/png;base64" in str(body)
            message = {"content": '{"color":"blue"}'}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    profile = Profile("openai_compatible", "test", "http://127.0.0.1:9911/v1")
    caps = Provider(profile, transport=httpx.MockTransport(server), token="").check()
    assert all(caps.values()) and calls == ["/v1/chat/completions"] * 3
    redirect = httpx.MockTransport(lambda r: httpx.Response(302, headers={"Location": "https://example.com"}))
    with pytest.raises(ValueError, match="302"):
        Provider(profile, transport=redirect, token="").complete("local")


def test_cancelled_run_keeps_completed_results_and_draft(line):
    from manufacturing_sim_s.ai import Project, PlantDraft, jobs, studies
    p = Project(PlantDraft(line), "interrupt").save()
    p.approve()
    p.run(60)
    before = studies.latest(p)
    job = jobs.start(p.name, p.revision, {"duration": 600, "replications": 10})
    assert jobs.status(job, cancel=True)["state"] == "cancelled"
    assert studies.latest(Project.open(p.name)) == before
    assert Project.open(p.name).draft.to_dict() == line


def test_live_evaluation_fixture_without_model_access(line):
    from pathlib import Path
    from runpy import run_path
    check = run_path(str(Path(__file__).parents[1] / "tools/check_ai_provider.py"))["check"]
    del line["components"]["b"]["processing_time"]

    class Prepared:
        def check(self):
            return {"vision": True}

        def complete(self, prompt, image):
            assert image.startswith(b"\x89PNG")
            return json.dumps({"draft": line, "floor": [0, 0, 800, 400], "boxes": {"b": [210, 350, 240, 380]}})

    assert check("fixture", Prepared())["questions"][0] == "What is the processing time for b?"


def test_optional_analyst_uses_recorded_evidence_and_preserves_results(line, tmp_path):
    from manufacturing_sim_s.ai import PlantDraft, Project, studies

    project = Project(PlantDraft(line), "private-name", ["confidential conversation"]).save()
    project.approve()
    original = project.run(60)
    assert "ai_analysis" not in studies.latest(project)
    prompts = []

    class Model:
        def complete(self, prompt, image):
            prompts.append(prompt)
            return json.dumps({
                "summary": {"text": "Review <script>alert()</script> throughput.",
                            "evidence": ["statistics.0.mean", "Units Produced"]},
                "causes": {"text": "Queueing may delay shipment.", "evidence": ["Average Waiting Time"]},
                "improvements": {"text": "Review machine capacity.", "evidence": ["machines.0.capacity"]},
                "financial": {"text": "Check handling rates.", "evidence": ["economics.total_cost"]},
                "experiments": {"text": "Compare lead times.", "evidence": ["Average Lead Time"]},
            })

    group = project.run(60, replications=2, analyst=Assistant(adapter=Model()), record_traces=False)
    saved = studies.latest(project)
    assert len(prompts) == 1 and "confidential" not in prompts[0] and "private-name" not in prompts[0]
    assert group.ai_analysis == saved["ai_analysis"]
    assert group.results[0].units_produced == original.units_produced
    sections = group.ai_analysis["sections"]
    assert len(sections) == 5
    assert sections[0]["evidence"][0]["value"] == saved["statistics"][0]["mean"]
    assert sections[3]["evidence"][0]["value"] == saved["economics"]["total_cost"]
    report = (project.root / "runs" / saved["run"] / "report.html").read_text(encoding="utf-8")
    assert "2 replications" in report and "&lt;script&gt;" in report and "<script>" not in report

    class Invalid:
        def complete(self, prompt, image):
            response = json.loads(Model().complete(prompt, image))
            response["summary"]["evidence"] = ["invented"]
            return json.dumps(response)

    failed = project.run(60, analyst=Assistant(adapter=Invalid()))
    assert "error" in failed.ai_analysis and failed.units_produced == original.units_produced
    assert len(prompts) == 3  # One correction attempt.
    path = failed.export_report(tmp_path / "measurements.html")
    assert "AI analysis unavailable" in path.read_text(encoding="utf-8") and "Units Produced" in path.read_text(encoding="utf-8")
    assert "invented" not in path.read_text(encoding="utf-8")

    class Single:
        def complete(self, prompt, image):
            response = json.loads(Model().complete(prompt, image))
            response["summary"]["evidence"] = ["Units Produced"]
            return json.dumps(response)

    original.export_report(path, analyst=Assistant(adapter=Single()))
    assert "Executive summary" in path.read_text(encoding="utf-8") and "single simulation run" in path.read_text(encoding="utf-8")
    original.export_report(path)
    assert "AI interpretation" not in path.read_text(encoding="utf-8")


def test_handling_draft_and_local_rule(line):
    from manufacturing_sim_s.ai import PlantDraft, Project, addons

    line["units"] = {"length": "m", "time": "min"}
    line["components"].update({
        "truck": dict(type="ElectricPalletTruck", position=[1, 1], speed=60, load_time=0.25),
        "driver": dict(type="Worker", position=[1, 1]),
        "b": dict(type="GravityRoller", position=[21, 2], width=3, depth=3,
                  length=6, speed=60, mtbf=2, mttr=0.5, accumulating=False),
    })
    line["connections"]["a>b"] = "truck"
    review = PlantDraft(line).review()
    assert not review.ready
    assert any(i.path == "connections.a>b" and "Who drives truck" in i.message for i in review.issues)
    line["connections"]["a>b"] = "truck+driver"
    project = Project(PlantDraft(line), "handling").save()
    spec = dict(name="scan", version=1, target="truck", hook="handling",
                description="Scan at pickup", expression="base + 3 * count if loading else base",
                tests=[dict(inputs=dict(base=15, count=1, loading=1), expected=18)])
    info = addons.manage(project, "create", spec=spec)
    addons.manage(project, "enable", "scan", approved_hash=info["hash"])
    project.approve()
    run = project.run(1)
    assert run.transporter_metrics.iloc[0].handling_time == 21
    assert run.parts[0].transport_time == pytest.approx(21 + 20 + 6)


def test_equipment_crew_draft(line):
    from manufacturing_sim_s.ai import PlantDraft

    line["components"].update({
        "bridge": dict(type="OverheadCrane", position=[1, 1], speed=5),
        "sam": dict(type="Worker", position=[2, 2], skills="crane_operator, transport"),
        "lee": dict(type="Worker", position=[2, 2], skills="rigging"),
        "b": dict(type="VerticalLift", position=[21, 2], width=3, depth=3,
                  operating_mode="semi_automatic", loading_worker="sam", load_time=2),
    })
    line["connections"]["a>b"] = "bridge"
    draft = PlantDraft(line)
    assert not draft.review().ready
    draft.update("components.bridge.operator", "sam")
    draft.update("components.bridge.loading_worker", "lee")
    draft.approve()
    run = draft.build().run(1)
    assert run.units_produced == 1
    assert run.worker_metrics.set_index("worker").loc["lee", "operating_machine_time"] == 15
    draft.update("components.bridge.operator", "unknown")
    assert not draft.review().ready
    draft.update("components.bridge.operator", None)
    draft.update("components.bridge.loading_worker", None)
    draft.update("components.bridge.operating_mode", "automatic")
    assert draft.review().ready


def test_warehouse_tables_and_transfer_edge(line, tmp_path):
    from manufacturing_sim_s.ai import PlantDraft
    line["draft_version"] = 2
    line["components"].update({
        "rack": dict(type="ASRS", name="Rack", position=[2, 24], width=5, depth=5),
        "feed": dict(type="Buffer", position=[24, 24], width=5, depth=5, capacity=3),
        "lee": dict(type="Worker", position=[2, 20], skills="transport"),
    })
    line["production"] = dict(
        inventory=[dict(sku="Plate", location="Line", storage="feed"),
                   dict(sku="Plate", location="Main", storage="Rack", initial=1,
                        picker="lee", pick_time=2, rotation="fefo")],
        injections=[dict(time=0, product="Plate")],
        transfers=[dict(time=1, sku="Plate", source="Main", destination="Line", quantity=1)],
        inventory_policy=[dict(dispatch="ready", rejected_kit="quarantine")])
    draft = PlantDraft(line)
    assert any(i.path == "connections.rack>feed" for i in draft.review().issues)
    draft.update("connections.rack>feed", "lee")
    draft = draft.with_tables(draft.export_tables(tmp_path))
    draft.approve()
    run = draft.build().run(100)
    assert run.units_produced == 1 and not run.material_balance.difference.any()
