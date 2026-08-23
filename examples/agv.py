"""An autonomous AGV moves material without a Worker."""

from manufacturing_sim_s import AGV, Machine, Plant, Product, Sink, Source

plant = Plant("AGV Example", 90, 35)
agv = AGV("AGV 1", (4, 3))
source = Source("Receiving", (2, 14), 6, 6, arrivals=50)
machine = Machine("Press", (34, 13), 8, 8, processing_time=60)
sink = Sink("Shipping", (70, 14), 6, 6)
product = Product("Housing", [source, machine, sink])
plant.add(agv, source, machine, sink, product)
plant.connect(source, machine, transporter=agv)
plant.connect(machine, sink, transporter=agv)
result = plant.run(duration=600, seed=42)
print(result.transporter_metrics)
