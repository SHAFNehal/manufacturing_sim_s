"""A bounded structured rework loop without an arbitrary callback."""

from manufacturing_sim_s import AGV, Machine, Plant, Product, ReworkRoute, Sink, Source

plant = Plant("Rework Example", 80, 30)
source = Source("Receiving", (2, 10), 5, 5, arrivals=60)
machine = Machine("Inspection", (27, 9), 8, 7, processing_time=20)
sink = Sink("Shipping", (58, 10), 5, 5)
agv = AGV("AGV 1", (2, 2))
decision = ReworkRoute(machine, probability=0.2, next_component=sink, max_reworks=2)
product = Product("Assembly", [source, machine, decision, sink])
plant.add(source, machine, sink, agv, product)
plant.connect(source, machine, transporter=agv)
plant.connect(machine, sink, transporter=agv)
result = plant.run(duration=600, seed=42, event_log=True)
print(result.part_metrics[["part_id", "processing_time", "completion_time"]])
