"""Phase 3 tests: Experiment sweeps, Optimizer, Gantt chart, Welch plot, paired-difference CI."""

from __future__ import annotations

import matplotlib.pyplot as plt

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
    compare_replications,
)


def _line_plant() -> Plant:
    plant = Plant("Line", 90, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=Exponential(25))
    m1 = Machine("M1", (24, 10), 6, 6, processing_time=Exponential(30), capacity=1)
    snk = Sink("Snk", (54, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=10)
    p = Product("A", [src, m1, snk])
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

    paired = compare_replications(r_base, r_fast, metrics=["average_lead_time"])
    assert len(paired) == 1
    assert paired.iloc[0]["mean_difference"] < 0

    fig1, _ = r_base.results[0].plot_gantt(path=tmp_path / "gantt.png")
    fig2, _ = r_base.welch_plot(metric="wip", window=3, path=tmp_path / "welch.png")
    assert (tmp_path / "gantt.png").exists()
    assert (tmp_path / "welch.png").exists()
    plt.close(fig1)
    plt.close(fig2)
