"""Build, validate, run, and export a complete custom manufacturing layout."""

from manufacturing_sim_s import AGV, Buffer, Machine, Plant, Product, Sink, Source


def build():
    """Construct the example line used in the layout tutorial and public replay."""
    plant = Plant("Custom Assembly Line", width=100, height=64)

    # Both docks face west. The buffer turns the flow back toward Shipping.
    receiving = Source("Receiving", (7, 44), 10, 10, arrivals=75)
    cutting = Machine("Cutting", (44, 44), 12, 10, processing_time=55)
    wip = Buffer("WIP Buffer", (81, 25), 10, 14, capacity=8)
    assembly = Machine("Assembly", (44, 10), 12, 10, processing_time=80)
    shipping = Sink("Shipping", (7, 10), 10, 10)
    agv = AGV("AGV 1", (10, 31), speed=6)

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
    result.export_html("outputs/animations/assembly.html")
    result.export_csv("outputs/csv/custom_layout")
