"""Deterministic machine audit scenarios and equipment acceptance checks."""
from itertools import product

import pytest

from manufacturing_sim_s import (
    Arrival, FailureProfile, Machine, Plant, PlantConfigurationError, Product,
    ProductionPlan, ResourcePool, ShiftSchedule, Sink, Source, Worker,
)


def cell(t=8, *, people=(), times=(0,), factory=Machine, **kwargs):
    plan = ProductionPlan(injections=[Arrival(time, "A") for time in times])
    plant = Plant("Audit", 80, 40, production_plan=plan)
    station = factory("M", (21, 1), 4, 4, processing_time=t, **kwargs)
    source, sink = Source("S", (1, 1), 4, 4), Sink("Z", (50, 1), 4, 4)
    plant.add(source, station, sink, *people, Product("A", [source, station, sink]))
    plant.connect(source, station, direct=True)
    plant.connect(station, sink, direct=True)
    return plant


def test_calendar_overlap_and_slot_clocks():
    shift = ShiftSchedule([(0, 5)], cycle_duration=10, preempt=True)
    for cycle, mtbf, repair in product((4, 8, 12), range(6, 15), (1, 2, 3)):
        failure = FailureProfile(mtbf, repair, mode="calendar_time")
        run = cell(cycle, shift_schedule=shift, failure_profile=failure).run(20)
        assert run.units_produced == 1
        assert run.machine_metrics.iloc[0].processing_time == cycle
        timeline = run._metrics.machines["M"].slot_timelines[0]
        for (start, state), (end, _) in zip(timeline, timeline[1:]):
            if state == "PROCESSING":
                for tick in range(int(start), int(end)):
                    assert shift.is_on_shift(tick) and tick % (mtbf + repair) < mtbf
    for preempt, expected in [(True, 10), (False, 8)]:
        run = cell(capacity=2, times=(0, 0), failure_profile=FailureProfile(5, 2, preempt=preempt)).run(15)
        assert [p.completion_time for p in run.parts] == [expected] * 2
    with pytest.raises(PlantConfigurationError):
        FailureProfile(0, 0)


def test_crew_availability_repair_and_window_accounting():
    shift = ShiftSchedule([(10, 20)], cycle_duration=20)
    lee = Worker("Lee", (22.25, 2.25), skills=["cut"], shift_schedule=shift)
    pat = Worker("Pat", (22.25, 2.25), skills=["fix"])
    pool = ResourcePool("Team", [lee, pat])
    run = cell(people=[pool], worker=pool, required_skill="cut").run(15)
    assert run.parts[0].completion_time == 18
    for crew in ([pat], pool):
        failure = FailureProfile(5, 2, repair_worker=crew, required_skill="fix")
        run = cell(people=[pool], failure_profile=failure).run(15)
        assert run.worker_metrics.active_time.sum() == 2
    for kwargs in (dict(worker=pool, required_skill="paint"), dict(setup_worker=lee),
                   dict(worker=pat, failure_profile=FailureProfile(5, 2, repair_worker=pat))):
        with pytest.raises(PlantConfigurationError):
            cell(people=[pat], **kwargs).validate()
    run = cell(people=[pat], worker=pat).run(10, warm_up=7)
    assert run.worker_metrics.active_time.sum() == 1
    assert cell(30).run(10).machine_metrics.iloc[0].scheduled_utilization == 1
    run = cell(2, shift_schedule=ShiftSchedule([(0, 5)], cycle_duration=10)).run(15)
    assert run.machine_metrics.iloc[0].off_shift_time == 5
    assert run.oee().iloc[0].oee == pytest.approx(.2)


def test_separator_conversion_and_persistence(tmp_path):
    from manufacturing_sim_s import Separator, StockItem
    from manufacturing_sim_s.ai import PlantDraft

    model = cell(2, factory=Separator, outputs=3)
    model.production_plan.inventory = [StockItem("A", "Stores", 1)]
    run = Plant.load_config(model.save_config(tmp_path / "split.json")).run(10)
    assert run.units_produced == 3 and not run.material_balance.difference.any()
    assert all(row.components == [run.parts[0].part_id] for row in run.genealogy.iloc[1:].itertuples())
    draft = PlantDraft(dict(draft_version=1, plant=dict(name="Split", width=80, height=40),
        components=dict(s=dict(type="Source", position=[1, 1], width=4, depth=4, arrivals=15),
                        m=dict(type="Separator", position=[21, 1], width=4, depth=4,
                               output_products="B, C", processing_time=2),
                        z=dict(type="Sink", position=[50, 1], width=4, depth=4)),
        products=dict(A=["s", "m"], B=["m", "z"], C=["m", "z"]),
        connections={"s>m": "direct", "m>z": "direct"}))
    draft.approve()
    run = Plant.load_config(draft.build().save_config(tmp_path / "named.json")).run(10)
    assert sorted(p.product.name for p in run.completed_parts) == ["B", "C"]
    assert not run.material_balance.difference.any()


def test_profiles_and_machine_phases(tmp_path):
    from manufacturing_sim_s import (
        CNC, Furnace, Gauge, InjectionMolder, Lathe, MachineCycle, Mill, Packer,
        Palletizer, Press, Printer3D, RobotCell, StockItem, Welder,
    )
    for spec, seconds, inputs, output in [
        (CNC(cuts="drill:2,finish:1", tool_change=1), 6, 1, 1),
        (Lathe(revolutions=100), 11, 1, 1), (Mill(path_length=2, feed=60), 3, 1, 1),
        (Press(strokes=2), 3, 1, 1), (InjectionMolder(3, 4), 5, 1, 3),
        (Furnace(2, 3, 5, 6), 12, 2, 2), (RobotCell(pick_time=2, place_time=3), 6, 1, 1),
        (Welder(seam_length=1, weld_speed=60), 2, 1, 1),
        (Gauge(nominal=4, tolerance=.1, bias=.2), 1, 1, 0),
        (Packer(3), 1, 3, 3), (Palletizer(2, 1, 2, 1), 3, 4, 4),
        (Printer3D(2, 2, 60), 5, 2, 2),
    ]:
        model = cell(1, times=(0,) * inputs, equipment=spec)
        run = Plant.load_config(model.save_config(tmp_path / "station.json")).run(15, seed=42)
        assert run.units_produced == output, spec
        assert run.machine_metrics.iloc[0].processing_time == seconds, spec
        assert not run.material_balance.difference.any()
        assert not run.machine_phases.empty
        if isinstance(spec, Palletizer):
            assert len({tuple(p.attributes["pallet_position"]) for p in run.parts}) == 4
    model = cell(1, equipment=Printer3D(1, 2, 60), cycle=MachineCycle(consumable="Resin"))
    model.production_plan.inventory = [StockItem("Resin", "Tank", 4, unit_cost=3)]
    run = model.run(15)
    assert run.stock_balance.iloc[0].closing == 2
    assert not run.material_balance.difference.any() and run.economics()["materials"] == 11
    run.export_csv(tmp_path)
    run.export_html(tmp_path / "replay.html")
    assert "Machine phases" in run.export_report(tmp_path / "report.html").read_text(encoding="utf-8")


def test_tending_shared_fixture_and_learning():
    from manufacturing_sim_s import CNC, MachineCycle, ManualStation, RobotCell
    w = Worker("Lee", (22.25, 2.25))
    cycle = MachineCycle(load_time=1, unload_time=1, unattended=True)
    run = cell(8, times=(0, 0), capacity=2, worker=w, people=[w], cycle=cycle).run(20)
    assert sorted(p.completion_time for p in run.parts) == [10, 11]
    assert run.worker_metrics.iloc[0].active_time == 4
    for spec, cycle in [(RobotCell(robot="Arm"), MachineCycle()), (None, MachineCycle(fixture="Jig"))]:
        run = cell(8, times=(0, 0), capacity=2, equipment=spec, cycle=cycle).run(20)
        assert sorted(p.completion_time for p in run.parts) == [8, 16]
    run = cell(8, times=(0, 0), worker=w, people=[w],
               equipment=ManualStation(learning=1, minimum_factor=.5)).run(20)
    assert [p.processing_time for p in run.parts] == [8, 4]
    run = cell(1, times=(0, 0), equipment=CNC("drill:1", tool_life=1, replacement_time=5)).run(20)
    assert run.parts[-1].completion_time == 9
    with pytest.raises(PlantConfigurationError):
        cell(equipment=RobotCell(reach=3, pick_distance=4)).validate()


def test_profile_drafts_and_mcp(tmp_path):
    from manufacturing_sim_s.ai import PlantDraft
    from manufacturing_sim_s.ai.mcp_server import get_capabilities
    from manufacturing_sim_s.equipment import PROFILES
    assert set(PROFILES) <= set(get_capabilities()["components"])
    for kind in PROFILES:
        draft = PlantDraft(dict(draft_version=2, plant=dict(name="Cell", width=80, height=40),
            components=dict(s=dict(type="Source", position=[1, 1], width=4, depth=4, arrivals=30),
                            m=dict(type=kind, position=[21, 1], width=4, depth=4, processing_time=2,
                                   load_time=1, loader="op", worker="op", repair_worker="tech",
                                   service_time=2, service_interval=60, mtbf=100, mttr=5),
                            op=dict(type="Worker", position=[22.25, 2.25], name="Lee", shift_windows="1-30"),
                            tech=dict(type="Worker", position=[1, 20]),
                            z=dict(type="Sink", position=[50, 1], width=4, depth=4)),
            products=dict(A=["s", "m", "z"]), connections={"s>m": "direct", "m>z": "direct"}))
        draft.approve()
        model = Plant.load_config(draft.build().save_config(tmp_path / "cell.json"))
        run = model.run(10)
        assert run.units_produced == 1 and run.machine_metrics.iloc[0].equipment == kind
        assert run.machine_phases.iloc[0].phase == "wait for load"


def test_multiple_output_order_quantities_and_surplus():
    from manufacturing_sim_s import InjectionMolder, ProductionOrder, Separator, StockItem
    for factory, extra in [(Separator, dict(outputs=3)), (Machine, dict(equipment=InjectionMolder(3)))]:
        plant = cell(1, times=(), factory=factory, **extra)
        plant.production_plan.inventory = [StockItem("A", "Stock", 2)]
        plant.production_plan.orders = [ProductionOrder("Five", "A", 5, 10)]
        run = plant.run(15)
        assert run.units_produced == 6 and run.order_metrics.iloc[0].completed == 5
        assert (run.genealogy.surplus_for == "Five").sum() == 1
        assert run.planning_metrics["fill_rate"] == 1 and not run.material_balance.difference.any()


def test_machine_setup_maintenance_and_shortages():
    from manufacturing_sim_s import Gauge, MachineCycle, Maintenance, StockItem
    tech = Worker("Tech", (22.25, 2.25))
    plan = cell(2, people=[tech], times=(0, 2), setup_worker=tech, setup_times={("A", "B"): 4},
                shift_schedule=ShiftSchedule([(0, 4)], cycle_duration=10))
    plan.add(Product("B", plan.products[0].route))
    plan.production_plan.injections[1] = Arrival(2, "B")
    assert plan.run(15).parts[-1].completion_time == 12
    plan = cell(2, people=[tech], times=(0, 5), cycle=MachineCycle(technician="Tech"),
                equipment=Gauge(calibrate_every=1, calibration_time=2))
    plan.operations.maintenance["M"] = Maintenance(4, 1)
    run = plan.run(15)
    assert run.worker_metrics.iloc[0].active_time == 3 and run.oee().iloc[0].services == 2
    plan = cell(cycle=MachineCycle(consumable="Wire"),
                failure_profile=FailureProfile(5, 1, mode="calendar_time"))
    plan.production_plan.inventory = [StockItem("Wire", "Stores")]
    run = plan.run(15)
    assert run.stalls and run.stock_balance.waiting.sum() == 1


def test_worker_snapshot_counts_only_elapsed_labor_and_can_resume():
    from manufacturing_sim_s import MachineCycle
    from manufacturing_sim_s.engine import SimulationEngine

    operator = Worker("Lee", (22.25, 2.25))
    tech = Worker("Pat", (22.25, 2.25))
    model = cell(8, people=[operator, tech], worker=operator,
                 cycle=MachineCycle(load_time=2, unload_time=2),
                 failure_profile=FailureProfile(5, 3, repair_worker=tech))
    engine = SimulationEngine(model, duration=12, warm_up=1, record_traces=False)

    def labor(run):
        return run.worker_metrics.set_index("worker").operating_machine_time.to_dict()

    # Load 0–2, process 2–7, repair 7–10, process 10–13, unload 13–15.
    for t, lee, pat in [(1.5, .5, 0), (6, 5, 0), (8, 6, 1), (12, 8, 3), (14, 10, 3)]:
        engine.step_until(t)
        snapshot = engine.build_result()
        assert labor(snapshot) == labor(engine.build_result()) == {"Lee": lee, "Pat": pat}
        assert snapshot.worker_metrics.active_time.sum() == lee + pat
    assert labor(engine.finish()) == {"Lee": 11, "Pat": 3}
    assert labor(snapshot) == {"Lee": 10, "Pat": 3}
