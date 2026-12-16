"""Phase 1 tests: breakdowns, changeovers, shifts, warm-up, conveyor, combiner, separator, queues, kanban."""

from __future__ import annotations

import pytest

from manufacturing_sim_s import (
    AGV,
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


def test_busy_time_failure_profile_with_repair_worker():
    plant = Plant("Breakdown", 80, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=10)
    tech = Worker("Tech", (2, 2), speed=10, skills="all")
    fp = FailureProfile(mtbf=Constant(25), mttr=Constant(15), mode="busy_time", repair_worker=tech)
    m = Machine("M", (22, 10), 6, 6, processing_time=10, failure_profile=fp)
    snk = Sink("Snk", (44, 10), 4, 4)
    agv = AGV("AGV", (10, 2), speed=40)
    p = Product("A", [src, m, snk])
    plant.add(src, tech, m, snk, agv, p)
    plant.connect(src, m, transporter=agv)
    plant.connect(m, snk, transporter=agv)

    res = plant.run(duration=60, seed=1)
    assert res.units_produced == 6
    mm = res.machine_metrics.set_index("machine").loc["M"]
    assert mm["down_time"] >= 30.0
    wm = res.worker_metrics.set_index("worker").loc["Tech"]
    assert wm["operating_machine_time"] >= 30.0


def test_sequence_dependent_setup_times():
    plant = Plant("Setup", 80, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=20)
    m = Machine(
        "M",
        (22, 10),
        6,
        6,
        processing_time=10,
        setup_times={("A", "B"): 30, ("B", "A"): 15},
    )
    snk = Sink("Snk", (44, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=40)
    pa = Product("A", [src, m, snk])
    pb = Product("B", [src, m, snk])
    src.product_mix = {pa: 0.5, pb: 0.5}
    plant.add(src, m, snk, agv, pa, pb)
    plant.connect(src, m, transporter=agv)
    plant.connect(m, snk, transporter=agv)

    res = plant.run(duration=200, seed=42)
    mm = res.machine_metrics.set_index("machine").loc["M"]
    assert mm["setup_time"] > 0
    assert res.units_produced == 10


def test_shift_schedule_pauses_machine_off_shift():
    # On-shift 0..50 and 100..200 (off-shift 50..100)
    shift = ShiftSchedule([(0, 50), (100, 200)], cycle_duration=200, preempt=True)
    plant = Plant("ShiftPlant", 80, 30, shift_schedule=shift)
    src = Source("Src", (2, 10), 4, 4, arrivals=20)
    m = Machine("M", (22, 10), 6, 6, processing_time=30)
    snk = Sink("Snk", (44, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=40)
    p = Product("A", [src, m, snk])
    plant.add(src, m, snk, agv, p)
    plant.connect(src, m, transporter=agv)
    plant.connect(m, snk, transporter=agv)

    res = plant.run(duration=120, seed=1)
    mm = res.machine_metrics.set_index("machine").loc["M"]
    assert mm["off_shift_time"] >= 45.0
    assert res.units_produced == 6


def test_warmup_resets_accumulators_while_preserving_live_wip():
    plant = Plant("Warmup", 80, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=10)
    m = Machine("M", (22, 10), 6, 6, processing_time=10)
    snk = Sink("Snk", (44, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=40)
    p = Product("A", [src, m, snk])
    plant.add(src, m, snk, agv, p)
    plant.connect(src, m, transporter=agv)
    plant.connect(m, snk, transporter=agv)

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
    p_wheel = Product("Wheel", [s_wheel, comb])
    plant.add(s_body, s_wheel, comb, snk, p_body, p_wheel, assembled)
    plant.connect(s_body, comb, direct=True)
    plant.connect(s_wheel, comb, direct=True)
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
