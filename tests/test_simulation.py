import pandas as pd
import pytest

from manufacturing_sim_s import (
    AGV,
    Constant,
    Forklift,
    Machine,
    Plant,
    Product,
    Sink,
    Source,
    Worker,
)
from manufacturing_sim_s.engine import SimulationEngine


def simple_plant(*, processing=10, arrivals=60, workers=1):
    plant = Plant("Simple", 70, 30)
    source = Source("Source", (2, 10), 4, 4, arrivals=Constant(arrivals))
    machine = Machine("Machine", (20, 10), 6, 6, processing_time=processing)
    sink = Sink("Sink", (42, 10), 4, 4)
    operators = [Worker(f"Worker {i+1}", (2, 2 + i * 2), skills="all") for i in range(workers)]
    machine.worker = operators[0] if workers == 1 else operators
    product = Product("A", [source, machine, sink])
    plant.add(source, machine, sink, operators, product)
    plant.connect(source, machine, worker=operators[0])
    plant.connect(machine, sink, worker=operators[0])
    return plant


def test_arrival_cutoff_and_wip_accounting_through_drain():
    result = simple_plant(processing=100).run(duration=120, seed=7, event_log=True)
    assert result.units_produced == 2
    assert result.elapsed_time > 120
    assert result.total_material_travel_distance == pytest.approx(2 * 42)
    assert result.maximum_wip >= 1
    assert result.average_wip > 0
    assert list(result.units_by_product.values()) == [2]
    assert result.part_history("Part-000001").iloc[-1]["event_type"] == "completed"
    assert not result.event_log.empty
    assert result.source_metrics.iloc[0]["units_released"] == 2
    timeline = result._metrics.machines["Machine"].state_timeline
    assert any(time >= 120 and state == "IDLE" for time, state in timeline)
    assert result.machine_metrics.iloc[0]["idle_time"] > 0
    expected_area = sum(part.completion_time - part.created_time for part in result.parts)
    assert result.average_wip == pytest.approx(expected_area / result.elapsed_time)
    product_row = result.product_metrics.iloc[0]
    assert product_row["average_wip"] == pytest.approx(result.average_wip)
    assert product_row["maximum_wip"] == result.maximum_wip


def test_reusing_a_plant_resets_all_transient_state():
    plant = simple_plant()
    first = plant.run(duration=120, seed=5, event_log=True)
    second = plant.run(duration=120, seed=5)
    assert first.headline_metrics.equals(second.headline_metrics)
    assert first.parts[0].part_id == second.parts[0].part_id == "Part-000001"
    assert not first.event_log.empty
    assert second.event_log.empty
    assert second._metrics.event_log == []


def test_parallel_capacity_reduces_queue_and_elapsed_time():
    plant = simple_plant(processing=100, arrivals=10)
    machine = plant.products[0].route[1]
    machine.worker = None
    one = plant.run(duration=50, seed=1)
    parallel = plant.copy()
    parallel.products[0].route[1].capacity = 2
    two = parallel.run(duration=50, seed=1)
    row = one.machine_metrics.iloc[0]
    assert one.units_produced == two.units_produced == 5
    assert row["maximum_queue_length"] > 0
    assert row["average_queue_waiting_time"] > 0
    assert two.elapsed_time < one.elapsed_time
    assert two.machine_metrics.iloc[0]["maximum_queue_length"] < row["maximum_queue_length"]


def test_collaborative_workers_divide_processing_time_perfectly():
    one = simple_plant(processing=100, arrivals=1000, workers=1).run(duration=1, seed=1)
    two = simple_plant(processing=100, arrivals=1000, workers=2).run(duration=1, seed=1)
    assert one.completed_parts[0].processing_time == 100
    assert two.completed_parts[0].processing_time == 50


def test_forklift_requires_and_tracks_worker_and_equipment_motion():
    plant = Plant("Forklift", 70, 30)
    source = Source("Source", (2, 10), 4, 4, arrivals=1000)
    machine = Machine("Machine", (22, 10), 6, 6, processing_time=10)
    sink = Sink("Sink", (45, 10), 4, 4)
    worker = Worker("Driver", (2, 2), skills="all")
    forklift = Forklift("Lift", (8, 2), speed=10)
    product = Product("A", [source, machine, sink])
    plant.add(source, machine, sink, worker, forklift, product)
    plant.connect(source, machine, worker=worker, transporter=forklift)
    plant.connect(machine, sink, worker=worker, transporter=forklift)
    result = plant.run(duration=1, seed=2)
    transport = result.transporter_metrics.iloc[0]
    labor = result.worker_metrics.iloc[0]
    assert transport["loaded_travel_distance"] == pytest.approx(45)
    assert transport["empty_travel_distance"] > 0
    assert transport["reserved_utilization"] >= transport["active_motion_utilization"]
    assert labor["loaded_travel_distance"] == transport["loaded_travel_distance"]


def test_result_exports_structured_data(tmp_path):
    result = simple_plant().run(duration=60, seed=1)
    paths = result.export_csv(tmp_path)
    assert {"headline", "machines", "workers", "parts", "from_to"} <= paths.keys()
    assert all(path.exists() for path in paths.values())
    assert isinstance(result.headline_metrics, pd.DataFrame)
    assert result.simpy_environment.now == result.elapsed_time
    assert "machines" in result.simpy_resources


def test_deadlock_free_opposing_multi_worker_machines():
    """Opposing worker orders [W1, W2] vs [W2, W1] must not deadlock."""
    plant = Plant("NoDeadlock", 100, 50)
    s1 = Source("S1", (2, 32), 4, 4, arrivals=15)
    s2 = Source("S2", (2, 10), 4, 4, arrivals=15)
    w1 = Worker("W1", (2, 2), speed=10, skills="all")
    w2 = Worker("W2", (8, 2), speed=10, skills="all")
    m1 = Machine("M1", (26, 32), 6, 6, processing_time=10, worker=[w1, w2])
    m2 = Machine("M2", (26, 10), 6, 6, processing_time=10, worker=[w2, w1])
    k1 = Sink("K1", (56, 32), 4, 4)
    k2 = Sink("K2", (56, 10), 4, 4)
    agv = AGV("AGV", (14, 2), speed=20)
    p1 = Product("P1", [s1, m1, k1])
    p2 = Product("P2", [s2, m2, k2])
    plant.add(s1, s2, w1, w2, m1, m2, k1, k2, agv, p1, p2)
    for o, d in ((s1, m1), (m1, k1), (s2, m2), (m2, k2)):
        plant.connect(o, d, transporter=agv)

    result = plant.run(duration=90, seed=7)
    assert result.units_produced == 12


def test_engine_stepping_and_headless_mode():
    """SimulationEngine supports stepping, state_snapshot, and headless record_traces=False."""
    plant = Plant("Step", 70, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=Constant(30))
    m = Machine("M", (22, 10), 6, 6, processing_time=10)
    snk = Sink("Snk", (44, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=20)
    p = Product("A", [src, m, snk])
    plant.add(src, m, snk, agv, p)
    plant.connect(src, m, transporter=agv)
    plant.connect(m, snk, transporter=agv)
    plant.validate()

    engine = SimulationEngine(plant, duration=120, seed=1, record_traces=False)
    engine.start()
    t1 = engine.step_until(50)
    assert t1 == pytest.approx(50.0)
    snap = engine.state_snapshot()
    assert snap["time"] == pytest.approx(50.0)
    assert "M" in snap["machines"]
    res = engine.finish()
    assert res.units_produced == 4
    # Headless mode skips per-part histories and paths
    assert all(len(part.history) == 0 for part in res.parts)
    assert len(res._metrics.transporters["AGV"].path) == 0
