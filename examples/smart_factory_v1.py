"""v1.0 Showcase: A* obstacle routing, AGV pool, breakdowns, changeovers, warm-up & HTML5 viewer."""

from manufacturing_sim_s import (
    AGV,
    Buffer,
    Constant,
    Exponential,
    FailureProfile,
    Machine,
    Plant,
    Product,
    ResourcePool,
    ShiftSchedule,
    Sink,
    Source,
    Worker,
)

plant = Plant(
    "Smart Factory v1.0",
    width=150,
    height=70,
    distance_method="astar",
    shift_schedule=ShiftSchedule([(0, 3_000), (3_300, 7_200)], cycle_duration=7_200),
)

receiving = Source("Receiving", (4, 28), 10, 10, arrivals=Exponential(45))
cutting = Machine(
    "Cutting",
    (32, 28),
    12,
    10,
    processing_time=30,
    setup_times={("Bracket", "Housing"): 20, ("Housing", "Bracket"): 15},
)
wip = Buffer("WIP Buffer", (64, 22), 10, 22, capacity=6)
tech = Worker("MaintTech", (8, 56), speed=5, skills="all")
assembly = Machine(
    "Assembly",
    (92, 28),
    12,
    10,
    processing_time=38,
    capacity=2,
    failure_profile=FailureProfile(
        mtbf=Exponential(900), mttr=Constant(90), mode="busy_time", repair_worker=tech
    ),
)
shipping = Sink("Shipping", (128, 28), 10, 10)

agv_1 = AGV("AGV 1", (6, 6), speed=7, home_position=(6.0, 6.0), return_to_home_after=30.0)
agv_2 = AGV("AGV 2", (70, 6), speed=7, home_position=(70.0, 6.0), return_to_home_after=30.0)
agv_pool = ResourcePool("AGV Fleet", [agv_1, agv_2], dispatch_rule="nearest_idle")

bracket = Product("Bracket", [receiving, cutting, wip, assembly, shipping], priority=2)
housing = Product("Housing", [receiving, cutting, wip, assembly, shipping], priority=1)
receiving.product_mix = {bracket: 0.6, housing: 0.4}

plant.add(receiving, cutting, wip, assembly, shipping, tech, agv_pool, bracket, housing)
plant.add_aisle((10, 12), (130, 12))
for origin, dest in zip(bracket.route, bracket.route[1:]):
    plant.connect(origin, dest, pool=agv_pool)

print(plant.validate())
result = plant.run(duration=3_600, warm_up=300, seed=42)
result.report()
viewer_path = result.export_html("outputs/animations/smart_factory_v1.html")
print(f"Interactive HTML5 viewer exported to: {viewer_path}")
