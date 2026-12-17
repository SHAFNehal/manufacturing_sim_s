"""Quality rejection modeled as a Scrap event rather than a location."""

from manufacturing_sim_s import AGV, Machine, Plant, Product, ScrapRoute, Sink, Source

plant = Plant("Scrap Example", 80, 30)
source = Source("Receiving", (2, 10), 5, 5, arrivals=60)
machine = Machine("Inspection", (27, 9), 8, 7, processing_time=20)
sink = Sink("Shipping", (58, 10), 5, 5)
agv = AGV("AGV 1", (2, 2))
decision = ScrapRoute(probability=0.1, next_component=sink, reason="failed inspection")
product = Product("Assembly", [source, machine, decision, sink])
plant.add(source, machine, sink, agv, product)
plant.connect(source, machine, transporter=agv)
plant.connect(machine, sink, transporter=agv)
result = plant.run(duration=600, seed=42)
print(result.units_produced, result.units_scrapped, result.scrap_rate)
