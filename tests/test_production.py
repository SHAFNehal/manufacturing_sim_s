"""Production scheduling, buffers, material flow and pull control."""

from __future__ import annotations

import pytest

from manufacturing_sim_s import (
    AGV,
    Buffer,
    Combiner,
    Constant,
    Conveyor,
    FailureProfile,
    Machine,
    Plant,
    Product,
    Separator,
    ShiftSchedule,
    Sink,
    Source,
    Worker,
)


def agv_line(*, arrivals=10, processing=10, shift=None, failure=None):
    plant = Plant("Line", 80, 30, shift_schedule=shift)
    source = Source("Src", (2, 10), 4, 4, arrivals=arrivals)
    machine = Machine("M", (22, 10), 6, 6, processing_time=processing, failure_profile=failure)
    sink = Sink("Snk", (44, 10), 4, 4)
    agv = AGV("AGV", (10, 2), speed=40)
    plant.add(source, machine, sink, agv, Product("A", [source, machine, sink]))
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    return plant


def test_busy_time_failure_profile_with_repair_worker():
    tech = Worker("Tech", (2, 2), speed=10, skills="all")
    fp = FailureProfile(mtbf=Constant(25), mttr=Constant(15), mode="busy_time", repair_worker=tech)
    plant = agv_line(failure=fp)
    plant.add(tech)
    res = plant.run(duration=60, seed=1)
    assert res.units_produced == 6
    mm = res.machine_metrics.set_index("machine").loc["M"]
    assert mm["down_time"] >= 30.0
    wm = res.worker_metrics.set_index("worker").loc["Tech"]
    assert wm["operating_machine_time"] >= 30.0


def test_batched_product_mix_and_sequence_dependent_setup():
    plant = Plant("Mix", 80, 35)
    source = Source(
        "Source", (2, 14), 5, 5, arrivals=10, batch_size=2,
        product_mix={"A": 0.5, "B": 0.5},
    )
    machine = Machine(
        "Shared", (28, 13), 8, 7,
        processing_times={"A": 4, "B": 6}, capacity=2,
        setup_times={("A", "B"): 30, ("B", "A"): 15},
    )
    sink = Sink("Sink", (58, 14), 5, 5)
    agv = AGV("AGV", (2, 2), speed=50)
    first = Product("A", [source, machine, sink])
    second = Product("B", [source, machine, sink])
    plant.add(source, machine, sink, agv, first, second)
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    result = plant.run(duration=100, seed=42)
    source_row = result.source_metrics.iloc[0]
    assert source_row["batches_released"] == 10
    assert source_row["units_released"] == 20
    assert source_row["product_A"] + source_row["product_B"] == 20
    assert result.units_produced == 20
    assert set(result.product_metrics["product"]) == {"A", "B"}
    assert {
        "throughput_scheduled",
        "throughput_elapsed",
        "average_wip",
        "maximum_wip",
    } <= set(result.product_metrics)
    assert result.machine_metrics.iloc[0]["setup_time"] > 0


def test_shift_schedule_pauses_machine_off_shift():
    # On-shift 0..50 and 100..200 (off-shift 50..100)
    shift = ShiftSchedule([(0, 50), (100, 200)], cycle_duration=200, preempt=True)
    plant = agv_line(arrivals=20, processing=30, shift=shift)
    res = plant.run(duration=120, seed=1)
    mm = res.machine_metrics.set_index("machine").loc["M"]
    assert mm["off_shift_time"] >= 45.0
    assert res.units_produced == 6


def test_warmup_resets_accumulators_while_preserving_live_wip():
    plant = agv_line()
    full = plant.run(duration=200, seed=1, warm_up=0)
    warmed = plant.run(duration=200, seed=1, warm_up=100)
    assert warmed.units_produced < full.units_produced
    assert warmed.observation_scheduled == pytest.approx(100.0)
    assert warmed.average_wip > 0


def test_conveyor_transit_and_direct_handoff():
    plant = Plant("Conv", 100, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=20)
    conv = Conveyor("Belt", (16, 11), 20, 4, speed=2.0, capacity=5)
    m = Machine("M", (46, 10), 6, 6, processing_time=5)
    snk = Sink("Snk", (66, 10), 4, 4)
    p = Product("A", [src, conv, m, snk])
    plant.add(src, conv, m, snk, p)
    for o, d in zip(p.route, p.route[1:]):
        plant.connect(o, d, direct=True)

    res = plant.run(duration=100, seed=1)
    assert res.units_produced == 5
    # 20 ft belt at 2 ft/s = 10 s transport_time
    assert res.average_transport_time == pytest.approx(10.0)
    assert res.completed_parts[0].travel_distance == pytest.approx(20.0)


def test_combiner_assembles_recipe_into_output_product():
    plant = Plant("Assembly", 100, 50)
    s_body = Source("S_Body", (2, 34), 4, 4, arrivals=20)
    s_wheel = Source("S_Wheel", (2, 10), 4, 4, arrivals=10)
    snk = Sink("Snk", (70, 22), 4, 4)
    comb = Combiner(
        "Assembly",
        (34, 20),
        8,
        8,
        processing_time=5,
        recipe={"Body": 1, "Wheel": 2},
        output_product="Car",
    )
    assembled = Product("Car", [comb, snk])
    p_body = Product("Body", [s_body, comb])
    rack = Buffer("Wheel rack", (18, 10), 5, 5, capacity=2)
    p_wheel = Product("Wheel", [s_wheel, rack, comb])
    plant.add(s_body, s_wheel, rack, comb, snk, p_body, p_wheel, assembled)
    plant.connect(s_body, comb, direct=True)
    plant.connect(s_wheel, rack, direct=True)
    plant.connect(rack, comb, direct=True)
    plant.connect(comb, snk, direct=True)

    res = plant.run(duration=100, seed=1)
    # 5 bodies and 10 wheels -> 5 assembled cars
    assert res.units_produced == 5
    assert res.units_by_product == {"Car": 5}


def test_separator_splits_incoming_part_into_multiple_outputs():
    plant = Plant("Unpack", 90, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=50)
    sep = Separator("Sep", (24, 10), 6, 6, processing_time=5, outputs=3)
    snk = Sink("Snk", (50, 10), 4, 4)
    p = Product("Unit", [src, sep, snk])
    plant.add(src, sep, snk, p)
    plant.connect(src, sep, direct=True)
    plant.connect(sep, snk, direct=True)

    res = plant.run(duration=100, seed=1)
    # 2 pallets arrive -> 6 units produced
    assert res.units_produced == 6


def test_priority_queue_discipline_serves_high_priority_first():
    plant = Plant("Prio", 80, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=1, batch_size=1)
    m = Machine("M", (22, 10), 6, 6, processing_time=20, queue_discipline="PRIORITY")
    snk = Sink("Snk", (44, 10), 4, 4)
    low = Product("Low", [src, m, snk], priority=1)
    high = Product("High", [src, m, snk], priority=10)
    src.product_mix = {low: 0.5, high: 0.5}
    plant.add(src, m, snk, low, high)
    plant.connect(src, m, direct=True)
    plant.connect(m, snk, direct=True)

    res = plant.run(duration=12, seed=7)
    by_prod = res.product_metrics.set_index("product")
    assert by_prod.loc["High", "average_waiting_time"] < by_prod.loc["Low", "average_waiting_time"]


def test_conwip_limit_caps_maximum_wip():
    plant = Plant("CONWIP", 80, 30, conwip_limit=3)
    src = Source("Src", (2, 10), 4, 4, arrivals=2)
    m = Machine("M", (22, 10), 6, 6, processing_time=15)
    snk = Sink("Snk", (44, 10), 4, 4)
    p = Product("A", [src, m, snk])
    plant.add(src, m, snk, p)
    plant.connect(src, m, direct=True)
    plant.connect(m, snk, direct=True)

    res = plant.run(duration=100, seed=1)
    assert res.maximum_wip <= 3
    assert res.units_produced >= 5


def test_finite_buffer_blocking_and_parallel_slot_accounting():
    """Slot state totals must equal capacity * elapsed_time and timelines stay monotonic."""
    plant = Plant("ParallelSlot", 100, 40)
    src = Source("Src", (2, 15), 4, 4, arrivals=10)
    m = Machine("M", (22, 15), 6, 6, processing_time=40, capacity=2)
    buf = Buffer("B", (44, 15), 6, 6, capacity=1)
    slow = Machine("Slow", (64, 15), 6, 6, processing_time=70)
    snk = Sink("Snk", (86, 15), 4, 4)
    agv = AGV("AGV", (2, 2), speed=30)
    p = Product("A", [src, m, buf, slow, snk])
    plant.add(src, m, buf, slow, snk, agv, p)
    for o, d in zip(p.route, p.route[1:]):
        plant.connect(o, d, transporter=agv)

    result = plant.run(duration=60, seed=1)
    mm = result.machine_metrics.set_index("machine")
    assert mm.loc["M", "blocked_time"] > 0
    buffer = result.buffer_metrics.iloc[0]
    assert buffer["maximum_occupancy"] == 1
    assert buffer["average_waiting_time"] > 0
    for name, row in mm.iterrows():
        total = (
            row["processing_time"]
            + row["setup_time"]
            + row["down_time"]
            + row["off_shift_time"]
            + row["blocked_time"]
            + row["starved_time"]
            + row["waiting_for_worker_time"]
            + row["idle_time"]
        )
        assert total == pytest.approx(row["capacity"] * result.elapsed_time, rel=1e-6)
        tl = result._metrics.machines[name].state_timeline
        times = [t for t, _ in tl]
        assert times == sorted(times)
