"""Regression tests for operations, replay, reporting and classroom use."""
import pytest

from manufacturing_sim_s import (
    AGV, Batch, Costs, Inspection, Machine, Maintenance, Operations, Order,
    Plant, PlantConfigurationError, Product, SimulationError, Sink, Source,
    Stock, Target, compare, export_comparison,
)
from manufacturing_sim_s.viewer import build_viewer_payload


def line(**options):
    plant = Plant("Class <A>", 90, 40, operations=Operations(**options))
    source = Source("Input", (2, 10), 4, 4, arrivals=10)
    machine = Machine("Oven", (30, 10), 4, 4, processing_time=4, queue_discipline="EDD")
    sink = Sink("Output", (60, 10), 4, 4)
    plant.add(source, machine, sink, Product("Plate", [source, machine, sink]))
    plant.connect(source, machine, direct=True)
    plant.connect(machine, sink, direct=True)
    return plant


def test_orders_stock_and_roundtrip(tmp_path):
    plant = line(orders=[Order("Normal", "Plate", 3, 40), Order("Urgent", "Plate", 1, 8, priority=4)],
                 stock={"Input": Stock(1, 0, 0, 3, 10)}, batches={"Oven": Batch(1, 1)})
    plant.add_kanban(*plant.components[:2], cards=2)
    plant.conwip_limit = 2
    clone = Plant.load_config(plant.save_config(tmp_path / "orders.json"))
    assert clone.operations == plant.operations
    run = clone.run(60, seed=1)
    assert run.parts[0].attributes["order"] == "Urgent"
    assert run.parts[1].created_time == 10
    assert run.units_produced == 4
    assert run.order_metrics.on_time.sum() == 4
    assert "stockout" in run.inventory.action.values
    assert run.maximum_wip <= 2
    assert clone.run(60, warm_up=9).order_metrics.completed.sum() == 4


def test_batch_maintenance_and_little_law():
    run = line(batches={"Oven": Batch(2, 2)}, maintenance={"Oven": Maintenance(20, 5)}).run(40)
    assert [p.completion_time for p in run.parts] == [14, 14, 39, 39]
    assert run.machine_metrics.iloc[0].processing_time == 8
    assert run.oee().iloc[0].services == 1
    assert run.oee({"Oven": 4}).iloc[0].oee == pytest.approx(8 / 40)
    assert run.little_law()["verified"]
    assert run.value_stream().seconds.sum() == pytest.approx(sum(p.lead_time for p in run.parts))
    partial = line(batches={"Oven": Batch(2, 2)}).run(30)
    assert len(partial.stalls) == 1 and partial.little_law()["verified"]


def test_inspection_returns_cards_and_grade():
    plant = line(inspection={"Oven": Inspection(1, 1)})
    plant.add_kanban(plant.components[0], plant.components[2], cards=1)
    run = plant.run(60)
    assert run.units_scrapped == 6 and not run.stalls
    assert run.economics()["cost_per_unit"] is None
    assert run.oee().iloc[0].quality == 0
    assert run.assess([Target("cost_per_unit", "<=", 5)])["score"] == 0
    plant.operations.inspection["Oven"] = Inspection(1, 0)
    escaped = plant.run(60)
    assert escaped.oee().iloc[0].escaped == 6
    assert escaped.units_produced == 6
    assert escaped.parts[0].attributes["escaped_defect"]


def test_economics_and_report(tmp_path):
    run = line().run(20)
    c = Costs(price=10, material=2, electricity=0, holding=0, purchase=0, installation=0)
    assert run.economics(c)["profit"] == 16
    rubric = [Target("units_produced", ">=", 2, 5), Target("machines", "<=", 0, 0, True)]
    assert run.assess(rubric)["score"] == 0
    assert run.assess(rubric[:1])["score"] == 5
    html = run.export_report(tmp_path / "report.html", costs=c, targets=rubric).read_text(encoding="utf-8")
    assert 'alt="Manufacturing Simulator (Small)"' in html and 'src="data:image/png;base64,' in html
    assert "Class &lt;A&gt;" in html and "Assessment" in html and "Waste indicators" in html
    assert "Value streams" in html and "required constraint failed" in html
    assert line().run(35, warm_up=2, record_traces=False).little_law()["verified"]


def test_crossing_traffic_default_and_opt_out():
    plant = Plant("Crossing", 100, 100)
    for i, (a, b) in enumerate([((5, 45), (85, 45)), ((45, 5), (45, 85))]):
        src = Source(f"S{i}", a, 4, 4, arrivals=100)
        sink = Sink(f"D{i}", b, 4, 4)
        agv = AGV(f"V{i}", a, speed=10)
        plant.add(src, sink, agv, Product(f"P{i}", [src, sink]))
        plant.connect(src, sink, transporter=agv)
    run = plant.run(1)
    assert run.transporter_metrics.traffic_wait.sum() == pytest.approx(8)
    plant.operations.traffic = False
    assert plant.run(1).elapsed_time == pytest.approx(run.elapsed_time - 8)


def test_charging_station_and_infeasible_trip():
    plant = line(range_ft=150, station=(4, 12), charge_seconds=10)
    a, b, c = plant.components
    agv = AGV("Cart", (3, 11), speed=10)
    plant.connect(a, b, transporter=agv)
    plant.connect(b, c, transporter=agv)
    run = plant.run(40, event_log=True)
    assert run.transporter_metrics.charges.sum() > 0
    assert run.transporter_metrics.charging_time.sum() > 0
    assert "charge" in run.event_log.event_type.values
    plant.operations.range_ft = 5
    with pytest.raises(SimulationError, match="battery"):
        plant.run(20)
    plant.operations.battery = False
    assert plant.run(40).elapsed_time < run.elapsed_time


def test_comparison_and_replay(tmp_path):
    groups = [line().run_replications(2, duration=i, seed=1) for i in (30, 40)]
    first, second = [g.results[0] for g in groups]
    page = export_comparison(groups, tmp_path / "groups.html").read_text(encoding="utf-8")
    assert page.count("data:image/png;base64,") == 1  # One logo across both replays.
    assert page.count("<iframe") == 2 and "95%" in page and "Δ +1.00" in page
    assert compare(first, second).export_html(tmp_path / "runs.html").exists()
    data = build_viewer_payload(first)
    assert data["bottleneck"] == "Oven" and data["parts"][0]["events"]
    assert data["parts"][0]["moves"][0][4:6] == [32, 12]
    with pytest.raises(ValueError, match="record_traces"):
        line().run(30, record_traces=False).export_html(tmp_path / "none.html")


def test_invalid_production_rules():
    with pytest.raises(PlantConfigurationError, match="Invalid product"):
        line(orders=[Order("bad", "Missing", 1, 1)]).validate()
    with pytest.raises(PlantConfigurationError, match="inspection probabilities"):
        line(inspection={"Oven": Inspection(1.1)}).validate()
    with pytest.raises(PlantConfigurationError, match="batch sizes"):
        line(batches={"Oven": Batch(3, 2)}).validate()


def test_invalid_charging_settings():
    with pytest.raises(PlantConfigurationError, match="station outside"):
        line(station=(999, 10)).validate()
    with pytest.raises(PlantConfigurationError, match="battery settings"):
        line(chargers=0).validate()


def test_underfilled_batch_ends_despite_calendar_failures():
    from manufacturing_sim_s import FailureProfile
    plant = line(batches={"Oven": Batch(2, 2)})
    plant.components[1].failure_profile = FailureProfile(mtbf=7, mttr=1, mode="calendar_time")
    result = plant.run(5, event_log=True)
    assert len(result.stalls) == 1
    assert "possible_deadlock" in result.event_log.event_type.values
    assert result.machine_metrics.iloc[0].maximum_queue_length == 1


def test_batch_maximum_with_simultaneous_orders():
    plant = line(orders=[Order("A", "Plate", 7, 100)], batches={"Oven": Batch(2, 4)})
    run = plant.run(20)
    assert [p.completion_time for p in run.parts] == [4] * 4 + [8] * 3
    assert run.oee().iloc[0].cycles == 2
    assert run.machine_metrics.iloc[0].maximum_queue_length == 7
