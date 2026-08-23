"""A Worker carries material and operates one Machine."""

from manufacturing_sim_s import Machine, Plant, Product, Sink, Source, Worker

plant = Plant("Manual Transport", 70, 30)
worker = Worker("Alex", (2, 2), skills=["transport", "cutting"])
source = Source("Receiving", (2, 10), 5, 5, arrivals=40)
machine = Machine(
    "Cutting", (24, 9), 8, 7, processing_time=50,
    worker=worker, required_skill="cutting",
)
sink = Sink("Shipping", (50, 10), 5, 5)
product = Product("Bracket", [source, machine, sink])
plant.add(source, machine, sink, worker, product)
plant.connect(source, machine, worker=worker)
plant.connect(machine, sink, worker=worker)
result = plant.run(duration=600, seed=42)
print(result.worker_metrics)
