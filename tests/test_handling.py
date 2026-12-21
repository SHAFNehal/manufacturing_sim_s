"""Hand-calculated transport and storage checks."""
import pytest

from manufacturing_sim_s import (
    AMR, ElectricPalletTruck, Forklift, HandCart, Operations, Order, OverheadCrane,
    PalletJack, Plant, PlantConfigurationError, Product, RailGuidedVehicle,
    ResourcePool, RobotArm, Sink, Source, TuggerTrain, Worker,
)


def shipment(vehicle, count=1, pooled=False):
    plant = Plant("Dock", 60, 40)
    source = Source("Dock", (4, 10), 4, 4, arrivals=100, batch_size=count)
    sink = Sink("Line", (24, 10), 4, 4)
    plant.add(source, sink, Product("Box", [source, sink]))
    driver = Worker("Driver", (5.25, 11.25)) if vehicle.operating_mode == "manual" and not vehicle.operator else None
    if pooled:
        plant.connect(source, sink, worker=driver, pool=ResourcePool("Fleet", [vehicle]))
    else:
        plant.connect(source, sink, worker=driver, transporter=vehicle)
    return plant


def test_handling_and_dispatch(tmp_path):
    for kind in (Forklift, PalletJack, ElectricPalletTruck, HandCart, AMR, RobotArm,
                 OverheadCrane, RailGuidedVehicle, TuggerTrain):
        options = {"reach": 21} if kind is RobotArm else {}
        vehicle = kind("Lift", (5, 11), width=2, depth=2, capacity=2, speed=5,
                       load_time=2, unload_time=3, dwell_time=0, **options)
        for pooled in (False, True):
            plant = shipment(vehicle, 3, pooled)
            clone = Plant.load_config(plant.save_config(tmp_path / "dock.json"))
            run = clone.run(1)
            assert sorted(p.completion_time for p in run.parts) == [14, 14, 27]
            stats = run.transporter_metrics.iloc[0]
            assert (stats.trips, stats.loaded_travel_distance, stats.handling_time) == (2, 40, 15)
            assert stats.reserved_utilization == pytest.approx(1)
            if vehicle.operating_mode == "manual":
                assert run.worker_metrics.iloc[0].active_time == 27


def test_workspace_and_dynamic_turn():
    with pytest.raises(PlantConfigurationError, match="reach"):
        shipment(RobotArm("Arm", (5, 11))).validate()
    with pytest.raises(PlantConfigurationError, match="rail"):
        shipment(RailGuidedVehicle("Rail", (5, 2))).validate()
    amr = AMR("AMR", (5, 2))
    plant = shipment(amr)
    plant.distance_method = "manhattan"
    path, distance = amr.path(plant, (1, 1), (6, 4), lambda p: (6, 1) in p)
    assert path == [(1, 1), (1, 4), (6, 4)] and distance == 8


def test_tugger_milk_run():
    plant = Plant("Milk run", 80, 40, operations=Operations(
        orders=[Order("A", "Box", 1, 100), Order("B", "Bin", 1, 100)]))
    dock = Source("Dock", (4, 10), 4, 4, arrivals=100)
    tug = TuggerTrain("Train", (4, 8), speed=5, capacity=2, dwell_time=5)
    driver = Worker("Driver", (5.25, 11.25))
    for name, x in (("Box", 24), ("Bin", 44)):
        stop = Sink(name + " stop", (x, 10), 4, 4)
        plant.add(dock, stop, Product(name, [dock, stop]))
        plant.connect(dock, stop, transporter=tug, worker=driver)
    run = plant.run(1)
    assert run.transporter_metrics.iloc[0].trips == 1
    assert sorted(p.travel_distance for p in run.parts) == [20, 40]
    assert [p.completion_time for p in run.parts] == [19, 28]
    from manufacturing_sim_s.viewer import build_viewer_payload
    from manufacturing_sim_s.visualization import _part_position
    assert _part_position(run, run.parts[1], 17) == (26, 12)
    replay = build_viewer_payload(run)
    assert [leg[:2] for leg in replay["parts"][1]["moves"]] == [[10, 14], [19, 23]]


def test_fixed_equipment_cycles_and_shared_repair(tmp_path):
    from manufacturing_sim_s import ASRS, Chute, Conveyor, FailureProfile, GravityRoller, VerticalLift

    def simulate(device):
        plant = Plant("Cell", 90, 40)
        src = Source("Input", (4, 10), 4, 4, arrivals=100, batch_size=2)
        out = Sink("Output", (56, 10), 4, 4)
        plant.add(src, device, out, Product("Gear", [src, device, out]))
        plant.connect(src, device, direct=True)
        plant.connect(device, out, direct=True)
        clone = Plant.load_config(plant.save_config(tmp_path / "fixed.json"))
        run = clone.run(1, event_log=True)
        return [p.completion_time for p in run.parts]

    args = ("Transport", (24, 10), 12, 4)
    assert simulate(ASRS(*args, capacity=1, store_time=3, retrieve_time=5)) == [8, 16]
    assert simulate(VerticalLift(*args)) == [4, 12]
    assert simulate(Chute(*args)) == [2, 4]
    assert simulate(GravityRoller(*args)) == [8, 8]
    boundary = FailureProfile(6, 3)
    assert simulate(Conveyor(*args, failure_profile=boundary)) == [6, 6]
    for mode in ("busy_time", "calendar_time"):
        profile = FailureProfile(4, 3, mode=mode)
        assert simulate(Conveyor(*args, failure_profile=profile)) == [9, 9]


def test_blocked_outlet_stops_nonaccumulating_belt():
    from manufacturing_sim_s import Buffer, Conveyor, Machine

    def run(accumulate):
        plant = Plant("Blocking", 120, 40)
        route = [
            Source("Source", (2, 10), 4, 4, arrivals=1),
            Conveyor("Belt", (20, 10), 10, 4, speed=1, accumulating=accumulate),
            Buffer("Queue", (40, 10), 4, 4, capacity=1),
            Machine("Mill", (60, 10), 4, 4, processing_time=10),
            Sink("Exit", (80, 10), 4, 4),
        ]
        plant.add(*route, Product("Box", route))
        for a, b in zip(route, route[1:]):
            plant.connect(a, b, direct=True)
        return plant.run(4).parts[-1].waiting_by_category

    assert run(False)["belt_stopped"] == 8
    assert "belt_stopped" not in run(True)


def test_driver_required_for_dispatch_and_parking():
    from manufacturing_sim_s import ResourceAssignmentError, ShiftSchedule, SkillError

    for pooled in (False, True):
        lift = Forklift("Lift", (4, 8), speed=5, home_position=(6, 12), return_to_home_after=1)
        plant = shipment(lift, pooled=pooled)
        edge = plant.connections[0]
        driver = edge.worker
        for invalid in (None, lift, Worker("Unregistered", (0, 0))):
            edge.worker = invalid
            with pytest.raises(ResourceAssignmentError, match="assigned Worker"):
                plant.validate()
        edge.worker = driver
        driver.skills = ["machining"]
        with pytest.raises(SkillError, match="transport"):
            plant.validate()
        driver.skills = ["transport"]
        driver.shift_schedule = ShiftSchedule([(5, 30)], cycle_duration=30)
        run = plant.run(20)
        assert run.parts[0].completion_time == 9
        assert run.worker_metrics.iloc[0].empty_travel_distance == 20
        assert run.transporter_metrics.iloc[0].empty_travel_distance == 20
        assert run._metrics.workers["Driver"].path[-1]["combined_with"] == "Lift"


def test_two_forklifts_share_one_driver():
    plant = Plant("Shared driver", 70, 40, operations=Operations(
        orders=[Order("A", "Box", 1, 100), Order("B", "Bin", 1, 100)]))
    dock = Source("Dock", (4, 10), 4, 4, arrivals=100)
    driver = Worker("Driver", (5.25, 11.25), speed=5)
    for name, x in (("Box", 24), ("Bin", 44)):
        stop = Sink(name + " stop", (x, 10), 4, 4)
        lift = Forklift(name + " lift", (4, 8), speed=5, load_time=2, unload_time=3)
        plant.add(dock, stop, Product(name, [dock, stop]))
        plant.connect(dock, stop, worker=driver, transporter=lift)
    run = plant.run(1)
    # First trip takes 9 s, then 4 s walking back to the second lift and 13 s driving/handling.
    assert [p.completion_time for p in run.parts] == [9, 26]
    assert run.worker_metrics.iloc[0].active_time == 26


def test_crane_crew_modes_and_saved_models(tmp_path):
    import json
    from manufacturing_sim_s import ResourceAssignmentError, SkillError

    operator = Worker("Operator", (5.25, 11.25), skills=["crane_operator"])
    rigger = Worker("Rigger", (5.25, 11.25), skills=["rigging"], speed=5)
    crane = OverheadCrane("Bridge", (4.5, 9.5), speed=5, operator=operator,
                          loading_worker=rigger, unloading_worker=rigger,
                          load_time=2, unload_time=3)
    for pooled in (False, True):
        plant = shipment(crane, pooled=pooled)
        file = plant.save_config(tmp_path / "crane.json")
        run = Plant.load_config(file).run(1)
        # Rigger walks 20 feet after the hook reaches discharge.
        assert run.parts[0].completion_time == 13
        labor = run.worker_metrics.set_index("worker")
        assert labor.loc["Operator", "active_time"] == 9
        assert labor.loc["Rigger", "operating_machine_time"] == 5
        assert labor.loc["Rigger", "empty_travel_distance"] == 20
        assert run.transporter_metrics.iloc[0].reserved_utilization == 1
    operator.skills = ["transport"]
    with pytest.raises(SkillError, match="crane_operator"):
        plant.validate()
    operator.skills = ["crane_operator"]
    rigger.skills = ["transport"]
    with pytest.raises(SkillError, match="rigging"):
        plant.validate()
    rigger.skills = ["rigging"]
    crane.operator = None
    with pytest.raises(ResourceAssignmentError, match="assigned Worker"):
        plant.validate()
    crane.operating_mode = "semi_automatic"
    assert plant.run(1).worker_metrics.set_index("worker").loc["Operator", "active_time"] == 0
    crane.operating_mode = "automatic"
    with pytest.raises(ResourceAssignmentError, match="semi_automatic"):
        plant.validate()
    crane.loading_worker = crane.unloading_worker = None
    plant = shipment(crane)
    assert plant.run(1).parts[0].completion_time == 9
    legacy = json.loads(plant.save_config(file).read_text(encoding="utf-8"))
    next(c for c in legacy["components"] if c["name"] == "Bridge").pop("operating_mode")
    file.write_text(json.dumps(legacy), encoding="utf-8")
    assert Plant.load_config(file).run(1).parts[0].completion_time == 9


def test_rail_and_lift_staffing(tmp_path):
    from manufacturing_sim_s import ResourceAssignmentError, VerticalLift

    worker = Worker("Lee", (5.25, 11.25), skills=["rail_operator", "lift_operator", "transport"])
    rail = RailGuidedVehicle("Rail", (4.5, 9.5), operating_mode="manual", operator=worker, speed=5)
    assert shipment(rail, pooled=True).run(1).worker_metrics.iloc[0].active_time == 4
    rail.operating_mode, rail.operator = "semi_automatic", None
    with pytest.raises(ResourceAssignmentError, match="loading_worker"):
        shipment(rail).validate()
    rail.load_time, rail.loading_worker = 3, worker
    assert shipment(rail).run(1).worker_metrics.iloc[0].active_time == 3
    lift = VerticalLift("Lift", (24, 10), 4, 4, operating_mode="manual", operator=worker)
    worker.position = (25.25, 11.25)
    plant = Plant("Warehouse", 80, 40)
    source = Source("Dock", (4, 10), 4, 4, arrivals=100)
    sink = Sink("Line", (54, 10), 4, 4)
    plant.add(source, lift, sink, Product("Kit", [source, lift, sink]))
    plant.connect(source, lift, direct=True)
    plant.connect(lift, sink, direct=True)
    assert plant.run(1).worker_metrics.iloc[0].active_time == 8
    lift.operating_mode, lift.operator = "semi_automatic", None
    lift.loading_worker, lift.load_time = worker, 3
    run = Plant.load_config(plant.save_config(tmp_path / "lift.json")).run(1)
    assert run.parts[0].completion_time == 7
    assert run.worker_metrics.iloc[0].active_time == 3
