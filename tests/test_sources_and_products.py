from manufacturing_sim_s import AGV, Machine, Plant, Product, Sink, Source


def test_source_batches_and_actual_product_mix_are_reported():
    plant = Plant("Mix", 80, 35)
    source = Source(
        "Source", (2, 14), 5, 5, arrivals=10, batch_size=2,
        product_mix={"A": 0.5, "B": 0.5},
    )
    machine = Machine(
        "Shared", (28, 13), 8, 7,
        processing_times={"A": 4, "B": 6}, capacity=2,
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
