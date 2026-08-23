"""Seeded stochastic arrivals and processing with replication statistics."""

from manufacturing_sim_s import AGV, Exponential, Machine, Normal, Plant, Product, Sink, Source

plant = Plant("Stochastic Example", 80, 30)
source = Source("Receiving", (2, 10), 5, 5, arrivals=Exponential(mean=50))
machine = Machine("Cutting", (27, 9), 8, 7, processing_time=Normal(mean=45, std=8))
sink = Sink("Shipping", (58, 10), 5, 5)
agv = AGV("AGV 1", (2, 2))
product = Product("Bracket", [source, machine, sink])
plant.add(source, machine, sink, agv, product)
plant.connect(source, machine, transporter=agv)
plant.connect(machine, sink, transporter=agv)
replications = plant.run_replications(10, duration=600, seed=42)
print(replications.summary)
