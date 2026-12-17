"""Two Products share a Machine but use different processing times/routes."""

from manufacturing_sim_s import AGV, Machine, Plant, Product, Sink, Source

plant = Plant("Multiple Products", 100, 40)
source = Source("Receiving", (2, 16), 6, 6, arrivals=35, product_mix={"A": 0.6, "B": 0.4})
shared = Machine(
    "Shared Mill", (34, 15), 9, 8,
    processing_times={"A": 40, "B": 70},
)
finish_b = Machine("Deburr", (55, 27), 8, 6, processing_times={"B": 25})
sink = Sink("Shipping", (78, 16), 6, 6)
agv = AGV("AGV 1", (3, 3))
product_a = Product("A", [source, shared, sink])
product_b = Product("B", [source, shared, finish_b, sink])
plant.add(source, shared, finish_b, sink, agv, product_a, product_b)
plant.connect(source, shared, transporter=agv)
plant.connect(shared, sink, transporter=agv)
plant.connect(shared, finish_b, transporter=agv)
plant.connect(finish_b, sink, transporter=agv)
result = plant.run(duration=900, seed=42)
print(result.product_metrics)
