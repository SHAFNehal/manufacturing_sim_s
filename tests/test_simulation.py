import math

import pandas as pd
import pytest

from manufacturing_sim_s import (
    AGV,
    Buffer,
    Constant,
    Forklift,
    Machine,
    Plant,
    Product,
    Sink,
    Source,
    Worker,
)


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


def test_deterministic_run_drains_wip_and_retains_histories():
    result = simple_plant(processing=100).run(duration=120, seed=7, event_log=True)
    assert result.units_produced == 2
    assert result.elapsed_time > 120
    assert result.total_material_travel_distance == pytest.approx(2 * 42)
    assert result.maximum_wip >= 1
    assert result.average_wip > 0
    assert list(result.units_by_product.values()) == [2]
    assert result.part_history("Part-000001").iloc[-1]["event_type"] == "completed"
    assert not result.event_log.empty


def test_machine_automatic_queue_metrics_are_recorded():
    result = simple_plant(processing=100, arrivals=10).run(duration=50, seed=1)
    row = result.machine_metrics.iloc[0]
    assert result.units_produced == 5
    assert row["maximum_queue_length"] > 0
    assert row["average_queue_waiting_time"] > 0


def test_machine_capacity_processes_parallel_positions():
    single = simple_plant(processing=100, arrivals=10)
    parallel = simple_plant(processing=100, arrivals=10)
    next(item for item in single.components if isinstance(item, Machine)).worker = None
    parallel_machine = next(item for item in parallel.components if isinstance(item, Machine))
    parallel_machine.worker = None
    parallel_machine.capacity = 2
    one = single.run(duration=50, seed=1)
    two = parallel.run(duration=50, seed=1)
    assert two.elapsed_time < one.elapsed_time
    assert two.machine_metrics.iloc[0]["maximum_queue_length"] < one.machine_metrics.iloc[0]["maximum_queue_length"]


def test_collaborative_workers_divide_processing_time_perfectly():
    one = simple_plant(processing=100, arrivals=1000, workers=1).run(duration=1, seed=1)
    two = simple_plant(processing=100, arrivals=1000, workers=2).run(duration=1, seed=1)
    assert one.completed_parts[0].processing_time == 100
    assert two.completed_parts[0].processing_time == 50


def test_finite_buffer_causes_upstream_blocking_and_time_weighted_metrics():
    plant = Plant("Buffer line", 100, 35)
    source = Source("Source", (2, 12), 4, 4, arrivals=10)
    fast = Machine("Fast", (18, 11), 6, 6, processing_time=5)
    buffer = Buffer("Buffer", (34, 10), 7, 8, capacity=1)
    slow = Machine("Slow", (52, 11), 6, 6, processing_time=100)
    sink = Sink("Sink", (72, 12), 4, 4)
    agv = AGV("AGV", (2, 2), speed=20)
    product = Product("A", [source, fast, buffer, slow, sink])
    plant.add(source, fast, buffer, slow, sink, agv, product)
    for origin, destination in zip(product.route, product.route[1:]):
        plant.connect(origin, destination, transporter=agv)
    result = plant.run(duration=50, seed=1)
    fast_metrics = result.machine_metrics.set_index("machine").loc["Fast"]
    buffer_metrics = result.buffer_metrics.iloc[0]
    assert fast_metrics["blocked_time"] > 0
    assert buffer_metrics["maximum_occupancy"] == 1
    assert buffer_metrics["average_waiting_time"] > 0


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


def test_reusing_a_plant_resets_all_transient_state():
    plant = simple_plant()
    first = plant.run(duration=120, seed=5)
    second = plant.run(duration=120, seed=5)
    assert first.headline_metrics.equals(second.headline_metrics)
    assert first.parts[0].part_id == second.parts[0].part_id == "Part-000001"


def test_result_exports_structured_data(tmp_path):
    result = simple_plant().run(duration=60, seed=1)
    paths = result.export_csv(tmp_path)
    assert {"headline", "machines", "workers", "parts", "from_to"} <= paths.keys()
    assert all(path.exists() for path in paths.values())
    assert isinstance(result.headline_metrics, pd.DataFrame)
    assert result.simpy_environment.now == result.elapsed_time
    assert "machines" in result.simpy_resources


def test_event_log_is_not_collected_unless_enabled():
    result = simple_plant().run(duration=60, seed=1)
    assert result.event_log.empty
    assert result._metrics.event_log == []


def test_time_weighted_wip_matches_exact_part_system_time_area():
    result = simple_plant().run(duration=120, seed=1)
    expected_area = sum(part.completion_time - part.created_time for part in result.parts)
    assert result.average_wip == pytest.approx(expected_area / result.elapsed_time)
    product_row = result.product_metrics.iloc[0]
    assert product_row["average_wip"] == pytest.approx(result.average_wip)
    assert product_row["maximum_wip"] == result.maximum_wip


def test_cutoff_is_exclusive_and_idle_state_is_recorded_after_schedule():
    result = simple_plant(processing=100, arrivals=60).run(duration=120, seed=1)
    assert result.source_metrics.iloc[0]["units_released"] == 2
    timeline = result._metrics.machines["Machine"].state_timeline
    assert any(time >= 120 and state == "IDLE" for time, state in timeline)
    assert result.machine_metrics.iloc[0]["idle_time"] > 0
