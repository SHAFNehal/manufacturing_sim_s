import pandas as pd

from manufacturing_sim_s import (
    AGV,
    Exponential,
    Machine,
    Plant,
    Product,
    Sink,
    Source,
    compare,
)


def stochastic_plant(name="Stochastic"):
    plant = Plant(name, 70, 30)
    source = Source("Source", (2, 10), 4, 4, arrivals=Exponential(20))
    machine = Machine("Machine", (22, 10), 6, 6, processing_time=15)
    sink = Sink("Sink", (45, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=20)
    product = Product("A", [source, machine, sink], attributes={"priority": "normal"})
    plant.add(source, machine, sink, agv, product)
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    return plant


def test_replication_seed_derivation_and_statistics_are_reproducible():
    first = stochastic_plant().run_replications(4, duration=200, seed=42)
    second = stochastic_plant().run_replications(4, duration=200, seed=42)
    assert first.raw.equals(second.raw)
    assert list(first.raw["seed"]) == [42, 43, 44, 45]
    assert {"mean", "standard_deviation", "ci_95_low", "ci_95_high"} <= set(first.summary)


def test_json_configuration_round_trip_preserves_results(tmp_path):
    plant = stochastic_plant()
    target = plant.save_config(tmp_path / "plant.json")
    loaded = Plant.load_config(target)
    assert loaded.products[0].attributes == {"priority": "normal"}
    original = plant.run(duration=200, seed=8)
    restored = loaded.run(duration=200, seed=8)
    assert original.headline_metrics.equals(restored.headline_metrics)


def test_scenario_comparison_contains_required_differences(tmp_path):
    baseline_plant = stochastic_plant("Baseline")
    baseline = baseline_plant.run(duration=200, seed=1)
    redesign_plant = baseline_plant.copy()
    redesign_plant.name = "Redesign"
    redesign_plant.move(next(x for x in redesign_plant.components if x.name == "Machine"), (18, 10))
    redesign = redesign_plant.run(duration=200, seed=1)
    comparison = compare(baseline, redesign)
    assert {
        "baseline_value",
        "scenario_value",
        "absolute_difference",
        "percentage_change",
    } <= set(comparison.dataframe)
    assert comparison.export_csv(tmp_path / "compare.csv").exists()
