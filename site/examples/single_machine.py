"""Smallest Source -> Machine -> Sink model."""

from manufacturing_sim_s import AGV, Machine, Plant, Product, Sink, Source

plant = Plant("Single Machine", 70, 30)
source = Source("Receiving", (2, 10), 5, 5, arrivals=30)
machine = Machine("Cutting", (24, 9), 8, 7, processing_time=45)
sink = Sink("Shipping", (50, 10), 5, 5)
agv = AGV("AGV 1", (2, 2))
product = Product("Bracket", [source, machine, sink])
plant.add(source, machine, sink, agv, product)
plant.connect(source, machine, transporter=agv)
plant.connect(machine, sink, transporter=agv)
print(plant.validate())
result = plant.run(duration=600, seed=42)
result.report()
