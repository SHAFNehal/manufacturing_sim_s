"""Phase 0 regression tests: core bug fixes, step-able engine, headless mode, Student-t CIs."""

from __future__ import annotations

import math

import pytest

from manufacturing_sim_s import (
    AGV,
    Buffer,
    Constant,
    Exponential,
    Forklift,
    Machine,
    Plant,
    Product,
    ReworkRoute,
    RoutingError,
    ScrapRoute,
    Sink,
    Source,
    Worker,
)
from manufacturing_sim_s.engine import SimulationEngine


def test_multi_decision_route_validates_downstream_edges():
    """Routes with multiple RouteDecisions must validate all downstream edges."""
    plant = Plant("MultiDecision", 120, 40)
    src = Source("Src", (2, 15), 5, 5, arrivals=20)
    m1 = Machine("M1", (22, 15), 6, 6, processing_time=10)
    m2 = Machine("M2", (48, 15), 6, 6, processing_time=10)
    snk = Sink("Snk", (80, 15), 5, 5)
    agv = AGV("AGV", (2, 2), speed=20)

    rework = ReworkRoute(m1, 0.25, m2, max_reworks=1)
    scrap = ScrapRoute(0.1, snk, reason="defect")
    prod = Product("P", [src, m1, rework, m2, scrap, snk])
    plant.add(src, m1, m2, snk, agv, prod)
    plant.connect(src, m1, transporter=agv)
    plant.connect(m1, m2, transporter=agv)
    # Missing m2 -> snk must be caught by validate()
    with pytest.raises(RoutingError, match="M2 -> Snk"):
        plant.validate()

    plant.connect(m2, snk, transporter=agv)
    assert "validation passed" in plant.validate()
    result = plant.run(duration=200, seed=42)
    assert result.units_produced + result.units_scrapped == 10


def test_plant_connect_replaces_existing_connection():
    """Calling plant.connect on an existing (origin, destination) replaces it."""
    plant = Plant("ReplaceConn", 80, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=60)
    m = Machine("M", (22, 10), 6, 6, processing_time=10)
    snk = Sink("Snk", (44, 10), 4, 4)
    worker = Worker("W", (2, 2), speed=2, skills="all")
    agv = AGV("AGV", (2, 2), speed=20)
    prod = Product("A", [src, m, snk])
    plant.add(src, m, snk, worker, agv, prod)
    plant.connect(src, m, worker=worker)
    plant.connect(m, snk, worker=worker)

    redesign = plant.copy()
    r_src = next(c for c in redesign.components if c.name == "Src")
    r_m = next(c for c in redesign.components if c.name == "M")
    r_snk = next(c for c in redesign.components if c.name == "Snk")
    r_agv = next(c for c in redesign.components if c.name == "AGV")
    redesign.connect(r_src, r_m, transporter=r_agv)
    redesign.connect(r_m, r_snk, transporter=r_agv)

    assert len(redesign.connections) == 2
    assert redesign.connection(r_src, r_m).transporter is r_agv

    base_res = plant.run(duration=120, seed=1)
    fast_res = redesign.run(duration=120, seed=1)
    assert fast_res.average_transport_time < base_res.average_transport_time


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


def test_per_slot_machine_state_accounting_and_monotonic_timeline():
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


def test_source_products_string_and_weighted_dict_roundtrip(tmp_path):
    """Source.products accepts a single string or weighted dict and round-trips through JSON."""
    plant = Plant("SrcMix", 80, 40)
    s1 = Source("S1", (2, 26), 4, 4, arrivals=20, products="A")
    s2 = Source("S2", (2, 10), 4, 4, arrivals=20)
    m = Machine("M", (24, 18), 6, 6, processing_time=5)
    snk = Sink("Snk", (50, 18), 4, 4)
    agv = AGV("AGV", (2, 2), speed=20)
    pa = Product("A", [s1, m, snk])
    pb = Product("B", [s2, m, snk])
    pc = Product("C", [s2, m, snk])
    s2.products = {pb: 0.75, pc: 0.25}
    plant.add(s1, s2, m, snk, agv, pa, pb, pc)
    for o, d in ((s1, m), (s2, m), (m, snk)):
        plant.connect(o, d, transporter=agv)

    res = plant.run(duration=200, seed=12)
    assert res.units_by_product["A"] == 10
    assert res.units_by_product["B"] > res.units_by_product["C"]

    cfg_path = plant.save_config(tmp_path / "mix.json")
    restored = Plant.load_config(cfg_path)
    restored_s2 = next(c for c in restored.components if c.name == "S2")
    assert isinstance(restored_s2.products, dict)
    assert len(restored_s2.products) == 2


def test_student_t_confidence_interval_for_small_replications():
    """ReplicationResult.summary must use Student-t (not 1.96) for small n."""
    plant = Plant("Stoch", 70, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=Exponential(20))
    m = Machine("M", (22, 10), 6, 6, processing_time=Exponential(15))
    snk = Sink("Snk", (44, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=20)
    p = Product("A", [src, m, snk])
    plant.add(src, m, snk, agv, p)
    plant.connect(src, m, transporter=agv)
    plant.connect(m, snk, transporter=agv)

    reps = plant.run_replications(replications=3, duration=300, seed=10)
    row = reps.summary.set_index("metric").loc["average_lead_time"]
    expected_margin = 4.302652729911275 * row["standard_deviation"] / math.sqrt(3)
    assert (row["ci_95_high"] - row["mean"]) == pytest.approx(expected_margin, rel=1e-5)


def test_stepable_engine_and_headless_mode():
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
