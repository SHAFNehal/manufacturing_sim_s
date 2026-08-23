import numpy as np

from manufacturing_sim_s import (
    AGV,
    ConditionalRoute,
    Machine,
    Plant,
    Product,
    ProbabilisticRoute,
    ReworkRoute,
    Route,
    ScrapRoute,
    Sink,
    Source,
)


def routing_plant(decision):
    plant = Plant("Advanced", 70, 30)
    source = Source("Source", (2, 10), 4, 4, arrivals=1000)
    machine = Machine("Machine", (22, 10), 6, 6, processing_time=10)
    sink = Sink("Sink", (45, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=20)
    decision.target = machine if isinstance(decision, ReworkRoute) else getattr(decision, "target", None)
    decision.next_component = sink
    product = Product("A", [source, machine, decision, sink])
    plant.add(source, machine, sink, agv, product)
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    return plant


def test_rework_loop_is_bounded_and_recorded():
    placeholder = Source("Placeholder", (0, 0), 1, 1, arrivals=1)
    sink_placeholder = Sink("Placeholder sink", (2, 0), 1, 1)
    decision = ReworkRoute(placeholder, 1.0, sink_placeholder, max_reworks=2)
    result = routing_plant(decision).run(duration=1, seed=3)
    part = result.completed_parts[0]
    assert part.processing_time == 30
    assert len(result.part_history(part.part_id).query("event_type == 'rework'")) == 2


def test_scrap_is_terminal_and_not_a_produced_unit():
    sink_placeholder = Sink("Placeholder sink", (2, 0), 1, 1)
    decision = ScrapRoute(1.0, sink_placeholder, reason="inspection")
    result = routing_plant(decision).run(duration=1, seed=3)
    assert result.units_produced == 0
    assert result.units_scrapped == 1
    assert result.scrap_rate == 1
    assert result.scrapped_parts[0].scrap_reason == "inspection"
    assert result.average_scrap_system_time > 0
    assert result.part_metrics.iloc[0]["scrap_system_time"] > 0


def test_probabilistic_parallel_branch_uses_declared_continuations():
    plant = Plant("Parallel", 100, 40)
    source = Source("Source", (2, 16), 5, 5, arrivals=5)
    first = Machine("Machine 1", (28, 27), 7, 6, processing_time=30)
    second = Machine("Machine 2", (28, 7), 7, 6, processing_time=30)
    sink = Sink("Sink", (72, 16), 5, 5)
    agv = AGV("AGV", (2, 2), speed=30)
    branch = ProbabilisticRoute(
        {first: 0.5, second: 0.5}, continuations={first: sink, second: sink}
    )
    product = Product("A", [source, branch, first, second, sink])
    plant.add(source, first, second, sink, agv, product)
    plant.connect(source, first, transporter=agv)
    plant.connect(source, second, transporter=agv)
    plant.connect(first, sink, transporter=agv)
    plant.connect(second, sink, transporter=agv)
    result = plant.run(duration=50, seed=42)
    processed = result.machine_metrics.set_index("machine")["processing_time"]
    assert result.units_produced == 10
    assert (processed > 0).all()


def test_conditional_route_reads_declarative_product_attributes():
    plant = Plant("Conditional", 100, 40)
    source = Source("Source", (2, 16), 5, 5, arrivals=1000)
    premium = Machine("Premium", (28, 27), 7, 6, processing_time=10)
    standard = Machine("Standard", (28, 7), 7, 6, processing_time=10)
    sink = Sink("Sink", (72, 16), 5, 5)
    agv = AGV("AGV", (2, 2), speed=30)
    decision = ConditionalRoute(
        "grade",
        {"premium": premium},
        standard,
        continuations={premium: sink, standard: sink},
    )
    product = Product(
        "A", [source, decision, premium, standard, sink], attributes={"grade": "premium"}
    )
    plant.add(source, premium, standard, sink, agv, product)
    for origin, destination in (
        (source, premium), (source, standard), (premium, sink), (standard, sink)
    ):
        plant.connect(origin, destination, transporter=agv)
    result = plant.run(duration=1, seed=1)
    processing = result.machine_metrics.set_index("machine")["processing_time"]
    assert processing["Premium"] > 0
    assert processing["Standard"] == 0
    assert result.parts[0].attributes["grade"] == "premium"
    by_product = ConditionalRoute("product_type", {"A": premium}, standard)
    assert by_product.choose(result.parts[0], np.random.default_rng(1)) is premium


def test_route_edges_form_a_connected_product_route():
    plant = Plant("Route edges", 70, 30)
    source = Source("Source", (2, 10), 4, 4, arrivals=1000)
    machine = Machine("Machine", (22, 10), 6, 6, processing_time=10)
    sink = Sink("Sink", (45, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=20)
    product = Product("A", [Route(source, machine), Route(machine, sink)])
    plant.add(source, machine, sink, agv, product)
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    assert product.route == [source, machine, sink]
    assert plant.run(duration=1, seed=1).units_produced == 1
