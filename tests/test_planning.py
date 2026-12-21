import pytest

from manufacturing_sim_s import (
    Arrival, ArrivalSchedule, Calendar, Combiner, Machine, Plant, PlantConfigurationError,
    Product, ProductionOrder, ProductionPlan, RateSchedule, RateWindow, Sink, Source,
    StockItem, Trigger,
)


def line(plan=None, schedule=None):
    plant = Plant("Cell", 100, 50, production_plan=plan)
    a = Source("In", (1, 1), 4, 4, arrival_plan=schedule)
    b = Machine("Cut", (20, 1), 4, 4, processing_time=3)
    c = Sink("Out", (40, 1), 4, 4)
    plant.add(a, b, c, Product("Tube", [a, b, c]))
    plant.connect(a, b, direct=True)
    plant.connect(b, c, direct=True)
    return plant


def test_plan_validation_and_save(tmp_path):
    with pytest.raises(PlantConfigurationError, match="Cyclic"):
        ProductionPlan(bom={"A": {"B": 1}, "B": {"A": 1}})
    with pytest.raises(PlantConfigurationError):
        RateSchedule([RateWindow(2, 1, 0)])
    p = line(ProductionPlan(calendars=[Calendar("In", 1, 20)]), ArrivalSchedule([Arrival(0, "Tube")]))
    from manufacturing_sim_s import FailureProfile, ShiftSchedule
    p.components[1].failure_profile = FailureProfile(100, 10)
    p.components[1].shift_schedule = ShiftSchedule([(0, 3600)])
    clone = Plant.load_config(p.save_config(tmp_path / "model.json"))
    assert clone.components[1].failure_profile.mttr.value == 10
    assert clone.components[1].shift_schedule
    clone.validate()
    assert clone.production_plan == p.production_plan
    assert clone.components[0].arrival_plan == p.components[0].arrival_plan


def test_arrivals_cutoff_and_events():
    plan = ProductionPlan(calendars=[Calendar("In", 2, 6), Calendar("In", 9, 11)],
                          triggers=[Trigger("machine", "Cut", "Tube")])
    plan.inject(0, "Tube", 2, lot="abc")
    p = line(plan)
    p.conwip_limit = 1
    run = p.run(10)
    assert [part.created_time for part in run.parts] == [2, 5, 9]
    assert run.replay_inputs() == plan.injections
    assert run.elapsed_time == 12
    p = line(schedule=ArrivalSchedule([Arrival(0, "Tube", 2)], repeat=4, max_units=5))
    assert list(p.run(9).input_log.quantity) == [2, 2, 1]
    p = line(schedule=RateSchedule([RateWindow(0, 5, 0), RateWindow(5, 10, 7200)]))
    times = list(p.run(10, seed=3).input_log.time)
    assert times and min(times) >= 5 and times == list(p.run(10, seed=3).input_log.time)


def test_stock_flow_and_pending():
    plan = ProductionPlan(inventory=[StockItem("Tube", "Stores", 1, lot_size=2, lead_time=5)])
    plan.inject(0, "Tube", 5)
    run = line(plan).run(6)
    assert [p.created_time for p in run.parts] == [0, 5, 5, 5, 5]
    end = run.inventory.iloc[-1]
    assert end.on_hand == 2 and end.reserved == end.on_order == 0
    run = line(plan).run(5)
    assert run.input_log.iloc[0].released == 1
    assert run.inventory.iloc[-1].waiting == 4
    from manufacturing_sim_s import Receipt
    plan = ProductionPlan(inventory=[StockItem("Tube", "Bin", 1)],
                          receipts=[Receipt(4, "Tube", 1, "partial")],
                          triggers=[Trigger("inventory", "Tube", "Tube")])
    plan.inject(1, "Tube")
    run = line(plan).run(8)
    assert list(run.input_log.cause) == ["injection", "inventory"]
    assert [p.created_time for p in run.parts] == [1, 4]
    assert run.parts[-1].attributes["stock_lot"] == "partial"


def assembly():
    plan = ProductionPlan(
        orders=[ProductionOrder("A", "Roller", 2, 50), ProductionOrder("B", "Roller", 1, 20, priority=2)],
        inventory=[StockItem("Shaft", "Rack", 1), StockItem("Ring", "Bin", 4)],
        bom={"Shaft": {"Ring": 2}, "Roller": {"Shaft": 1, "Tube": 1}})
    p = Plant("Assembly", 120, 50, production_plan=plan)
    a = Source("In", (1, 1), 4, 4)
    b = Combiner("Press", (20, 1), 4, 4, processing_time=2, recipe={"Ring": 2}, output_product="Shaft")
    c = Combiner("Fit", (40, 1), 4, 4, processing_time=3, recipe=plan.bom["Roller"], output_product="Roller")
    z = Sink("Out", (60, 1), 4, 4)
    p.add(a, b, c, z, Product("Ring", [a, b]), Product("Tube", [a, c]),
          Product("Shaft", [b, c]), Product("Roller", [c, z]))
    for u, v in [(a, b), (a, c), (b, c), (c, z)]:
        p.connect(u, v, direct=True)
    return p


def test_netted_kits_and_lineage(tmp_path):
    p = Plant.load_config(assembly().save_config(tmp_path / "kits.json"))
    run = p.run(50)
    assert len(run.completed_parts) == 3
    p.conwip_limit = 2
    limited = p.run(50)
    assert limited.units_produced == 3 and not limited.stalls
    assert (limited.kit_readiness.waiting == 0).all()
    p.conwip_limit = 1
    with pytest.raises(PlantConfigurationError, match="complete kit"):
        p.run(50)
    assert len(run.input_log) == 7
    assert run.planning_metrics["otif"] == 1
    assert (run.material_balance.difference == 0).all()
    balance = run.stock_balance
    assert (balance.opening + balance.received - balance.issued - balance.shipped == balance.closing).all()
    assert "Stock balance" in run.export_report(tmp_path / "plan.html").read_text(encoding="utf-8")
    from manufacturing_sim_s.viewer import build_viewer_payload
    assert len(build_viewer_payload(run)["planning"]) == 4
    assert run.completed_parts[0].attributes["order"] == "B"
    index = {part.part_id: part for part in run.parts}
    for part in run.parts:
        for child in part.attributes.get("from_parts", []):
            assert index[child].attributes["_unit"] == part.attributes["_unit"]


def test_priority_and_quality_shortfall():
    from manufacturing_sim_s import Inspection
    plan = ProductionPlan(orders=[ProductionOrder("Normal", "Tube", 2, 10),
                                  ProductionOrder("Rush", "Tube", 1, 9, release=3, priority=2)],
                          calendars=[Calendar("In", 5, 10)])
    p = line(plan)
    p.operations.inspection["Cut"] = Inspection(1, 1)
    run = p.run(10)
    assert run.parts[0].attributes["order"] == "Rush"
    assert len(run.parts) == 3
    assert run.order_metrics.rejected_units.sum() == 3
    assert set(run.order_metrics.status) == {"closed with shortfall"}
    assert run.genealogy.rejection.notna().all()


def test_csv_round_trip_and_bad_field(tmp_path):
    plan = assembly().production_plan
    plan.schedules["Extra"] = ArrivalSchedule([Arrival(2, "Cap", attributes={"color": "blå"})])
    plan.to_csv(tmp_path)
    assert ProductionPlan.from_csv(tmp_path).to_dict() == plan.to_dict()
    (tmp_path / "orders.csv").write_text("name,product,quantity,due\nA,Tube,bad,123", encoding="utf8")
    with pytest.raises(PlantConfigurationError, match="orders.csv row 2.*quantity"):
        ProductionPlan.from_csv(tmp_path)


def test_manual_assembly_project(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from manufacturing_sim_s.ai import project, webapp
    monkeypatch.setattr(project, "PROJECTS", tmp_path)
    origin = "http://127.0.0.1:8911"
    client = TestClient(webapp.make_app("token", origin), base_url=origin)
    client.headers.update({"Authorization": "Bearer token", "Origin": origin})
    p = assembly()
    draft = dict(draft_version=2, plant=dict(name="Rollers", width=120, height=50),
                 components={}, products={r.name: [c.name for c in r.route] for r in p.products},
                 connections={c.origin.name + ">" + c.destination.name: "direct" for c in p.connections},
                 production=p.production_plan.to_records())
    for c in p.components:
        row = dict(type=type(c).__name__, position=c.position, width=c.width, depth=c.depth)
        if isinstance(c, Combiner):
            row.update(processing_time=c.processing_time.value, output_product=c.output_product)
        draft["components"][c.name] = row
    saved = client.post("/api/manual", json={"draft": draft}).json()
    assert saved["ready"], saved
    loaded = project.Project.open(saved["name"])
    copy = loaded.draft.with_tables(loaded.draft.export_tables(tmp_path / "factory"))
    assert copy.review().ready
    loaded.approve(saved["revision"])
    assert loaded.run(50).units_produced == 3
    from manufacturing_sim_s.ai import mcp_server as mcp
    assert "bom" in mcp.get_capabilities()["production"]
    update = mcp.update_draft(saved["name"], {"production.orders": [dict(name="C", product="Roller", quantity=1, due=50)]})
    assert mcp.run_simulation(saved["name"], update["revision"], 50)["headline"][0]["value"] == 1
    with pytest.raises(PlantConfigurationError, match="100000"):
        ProductionPlan(orders=[ProductionOrder("D", "Roller", 100001, 50)]).check_project_limits(50)
    assert client.get("/assets/editor.js").status_code == 200
    assert client.post("/api/table", json={"table": "orders", "csv": "quantity\ninvalid"}).status_code == 400


def test_roller_delivery_sensitivity(tmp_path):
    from pathlib import Path
    from runpy import run_path

    example = run_path(str(Path(__file__).resolve().parents[1] / "examples" / "roller_orders.py"))
    orders = example["study"](tmp_path)
    assert orders.groupby("scenario").completed.sum().to_dict() == {"Planned": 109, "Delayed": 109}
    assert orders.loc[orders.order == "Rush", "on_time"].tolist() == [12, 4]
    page = (tmp_path / "comparison.html").read_text(encoding="utf-8")
    assert "OTIF" in page and "Δ -8.00" in page
    delayed = Plant.load_config(tmp_path / "delayed" / "plant.json").run(57600, seed=42)
    assert delayed.maximum_wip <= 36 and delayed.planning_metrics["otif"] == 1/3
    assert delayed.transporter_metrics.charges.sum() > 0


def test_inventory_windows_and_provenance():
    from manufacturing_sim_s import Receipt

    plan = ProductionPlan(inventory=[StockItem("Tube", "Bin", 1, lot_size=10, lead_time=5)])
    plan.inject(9, "Tube")
    for end in (10, 14):
        run = line(plan).run(end)
        stock = run.stock_balance.iloc[0]
        assert (stock.on_order, stock.closing, stock.stockout_seconds) == (10, 0, end - 9)
        assert stock.unit_hours == pytest.approx(9 / 3600)
    plan = ProductionPlan(inventory=[StockItem("Tube", "Bin", 2, unit_cost=1)],
                          orders=[ProductionOrder("Order", "Tube", 1, 5)])
    run = line(plan).run(10, warm_up=5)
    assert run.order_metrics.iloc[0].completed == 1 and run.units_produced == 0
    assert run.economics()["materials"] == run.material_balance.difference.sum() == 0
    assert run.stock_balance.iloc[0].observed_unit_hours == pytest.approx(5 / 3600)
    plan = ProductionPlan(inventory=[StockItem("Tube", "Bin")], receipts=[Receipt(5, "Tube", 1)])
    plan.inject(0, "Tube")
    assert line(plan).run(10).stock_balance.iloc[0].stockouts == 1
    with pytest.raises(PlantConfigurationError):
        plan.inject(1, "Tube", attributes={"stock_lot": "fake"})
