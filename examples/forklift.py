"""A Worker-operated Forklift transports one unit per trip."""

from manufacturing_sim_s import Forklift, Machine, Plant, Product, Sink, Source, Worker

plant = Plant("Forklift Example", 90, 35)
driver = Worker("Driver", (2, 2), skills="all")
forklift = Forklift("Forklift 1", (7, 2))
source = Source("Receiving", (2, 14), 6, 6, arrivals=50)
machine = Machine("Press", (34, 13), 8, 8, processing_time=60)
sink = Sink("Shipping", (70, 14), 6, 6)
product = Product("Housing", [source, machine, sink])
plant.add(driver, forklift, source, machine, sink, product)
plant.connect(source, machine, worker=driver, transporter=forklift)
plant.connect(machine, sink, worker=driver, transporter=forklift)
result = plant.run(duration=600, seed=42)
print(result.transporter_metrics)
