"""Build, validate, run, and export a complete custom manufacturing layout."""

from manufacturing_sim_s import AGV, Buffer, Machine, Plant, Product, Sink, Source


def build():
    """Construct the example line used in the layout tutorial and public replay."""
    plant = Plant("Custom Assembly Line", width=145, height=60)

    receiving = Source("Receiving", (5, 25), 10, 10, arrivals=75)
    cutting = Machine("Cutting", (30, 25), 12, 10, processing_time=55)
    wip = Buffer("WIP Buffer", (58, 23), 10, 14, capacity=8)
    assembly = Machine("Assembly", (84, 25), 12, 10, processing_time=80)
    shipping = Sink("Shipping", (120, 25), 10, 10)
    agv = AGV("AGV 1", (5, 5), speed=6)

    bracket = Product("Bracket", [receiving, cutting, wip, assembly, shipping])
    plant.add(receiving, cutting, wip, assembly, shipping, agv, bracket)

    for origin, destination in zip(bracket.route, bracket.route[1:]):
        plant.connect(origin, destination, transporter=agv)
    return plant


if __name__ == "__main__":
    plant = build()
    print(plant.validate())
    result = plant.run(duration=3_600, seed=42)
    result.report()
    result.export_csv("outputs/csv/custom_layout")
