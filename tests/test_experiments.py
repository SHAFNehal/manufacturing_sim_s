"""Replications, configuration round trips, design comparisons and optimization."""

from __future__ import annotations

import math

import matplotlib.pyplot as plt
import pytest

from manufacturing_sim_s import (
    AGV,
    ChoiceParam,
    Experiment,
    Exponential,
    IntParam,
    Machine,
    Optimizer,
    Plant,
    Product,
    Sink,
    Source,
    Worker,
    compare,
    compare_replications,
)


def _line_plant() -> Plant:
    plant = Plant("Line", 90, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=Exponential(25))
    m1 = Machine("M1", (24, 10), 6, 6, processing_time=Exponential(30), capacity=1)
    snk = Sink("Snk", (54, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=10)
    p = Product("A", [src, m1, snk], attributes={"priority": "normal"})
    plant.add(src, m1, snk, agv, p)
    plant.connect(src, m1, transporter=agv)
    plant.connect(m1, snk, transporter=agv)
    return plant


def test_experiment_grid_and_lhs_sweeps():
    plant = _line_plant()
    exp = Experiment(
        plant,
        factors={"M1.capacity": [1, 2], "AGV.speed": [5.0, 15.0]},
        replications=2,
        duration=300,
        seed=42,
        sampling="grid",
        max_workers=1,
    )
    res = exp.run()
    assert len(res.dataframe) == 4
    best = res.best("average_lead_time", direction="minimize")
    assert best["M1.capacity"] == 2

    lhs = Experiment(
        plant,
        factors={"M1.capacity": [1, 2, 3], "AGV.speed": [4.0, 8.0, 16.0]},
        replications=2,
        duration=200,
        seed=42,
        sampling="lhs",
        n_samples=3,
        max_workers=1,
    ).run()
    assert len(lhs.dataframe) == 3


def test_optimizer_finds_capacity_to_minimize_lead_time():
    plant = _line_plant()
    opt = Optimizer(
        plant,
        parameters=[
            IntParam("M1.capacity", 1, 3),
            ChoiceParam("AGV.speed", [4.0, 12.0, 24.0]),
        ],
        objective="average_lead_time",
        direction="minimize",
        budget=8,
        replications=2,
        duration=300,
        seed=7,
    )
    out = opt.run()
    assert out.best_params["M1.capacity"] >= 2
    assert len(out.history) == 8
    assert out.best_score > 0


def test_gantt_welch_and_paired_replications(tmp_path):
    base = _line_plant()
    fast = base.copy()
    next(c for c in fast.components if c.name == "M1").capacity = 2

    r_base = base.run_replications(replications=3, duration=300, seed=10)
    r_fast = fast.run_replications(replications=3, duration=300, seed=10)

    row = r_base.summary.set_index("metric").loc["average_lead_time"]
    # Student-t critical value for a two-sided 95% interval with two degrees of freedom.
    margin = 4.302652729911275 * row["standard_deviation"] / math.sqrt(3)
    assert row["ci_95_high"] - row["mean"] == pytest.approx(margin, rel=1e-5)

    paired = compare_replications(r_base, r_fast, metrics=["average_lead_time"])
    assert len(paired) == 1
    assert paired.iloc[0]["mean_difference"] < 0

    fig1, _ = r_base.results[0].plot_gantt(path=tmp_path / "gantt.png")
    fig2, _ = r_base.welch_plot(metric="wip", window=3, path=tmp_path / "welch.png")
    assert (tmp_path / "gantt.png").exists()
    assert (tmp_path / "welch.png").exists()
    plt.close(fig1)
    plt.close(fig2)


def test_json_round_trip_reproduces_seeded_replications(tmp_path):
    plant = _line_plant()
    loaded = Plant.load_config(plant.save_config(tmp_path / "plant.json"))
    assert loaded.products[0].attributes == {"priority": "normal"}
    first = plant.run_replications(4, duration=200, seed=42)
    second = loaded.run_replications(4, duration=200, seed=42)
    assert first.raw.equals(second.raw)
    assert list(first.raw["seed"]) == [42, 43, 44, 45]
    assert {"mean", "standard_deviation", "ci_95_low", "ci_95_high"} <= set(first.summary)
    for original, restored in zip(first.results, second.results):
        assert original.headline_metrics.equals(restored.headline_metrics)


def test_copy_and_compare_redesigned_connections(tmp_path):
    plant = Plant("Baseline", 80, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=60)
    machine = Machine("M", (22, 10), 6, 6, processing_time=10)
    sink = Sink("Sink", (44, 10), 4, 4)
    worker = Worker("W", (2, 2), speed=2)
    plant.add(src, machine, sink, worker, Product("A", [src, machine, sink]))
    plant.connect(src, machine, worker=worker)
    plant.connect(machine, sink, worker=worker)
    baseline = plant.run(duration=120, seed=1)

    redesign = plant.copy()
    redesign.name = "Redesign"
    # Keep the transport distance constant when changing the handler.
    moved = redesign.move(sink, (40, 16))
    assert moved.position == (40, 16)
    assert sink.position == (44, 10)
    agv = AGV("AGV", (2, 2), speed=20)
    start, station, end = redesign.products[0].route
    assert redesign.distance(station, end) == plant.distance(machine, sink)
    redesign.connect(start, station, transporter=agv)
    redesign.connect(station, end, transporter=agv)
    assert len(redesign.connections) == 2
    assert redesign.connection(start, station).transporter is agv
    assert plant.connection(src, machine).worker is worker
    trial = redesign.run(duration=120, seed=1)
    assert trial.average_transport_time < baseline.average_transport_time
    comparison = compare(baseline, trial)
    assert {
        "baseline_value",
        "scenario_value",
        "absolute_difference",
        "percentage_change",
    } <= set(comparison.dataframe)
    assert comparison.export_csv(tmp_path / "compare.csv").exists()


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
