"""Compare a single-pallet truck with a four-place milk run feeding two cells.

All times are illustrative seconds. Positions and travel distances are in feet.
"""
from pathlib import Path

from manufacturing_sim_s import (
    AMR, ASRS, ElectricPalletTruck, GravityRoller, Machine, Operations, Order, Plant,
    Product, RobotArm, Sink, Source, TuggerTrain, Worker, export_comparison,
)


def build(milk_run=False):
    """Release two totes per cell every three minutes for half an hour."""
    orders = [
        Order(f"{cell}-{wave}", cell, 2, due=180 * (wave + 1), release=180 * wave)
        for wave in range(10) for cell in ("Left", "Right")
    ]
    name = "Four-place tugger" if milk_run else "Single pallet truck"
    plant = Plant(name, 150, 90, operations=Operations(orders=orders),
                  distance_method="manhattan")
    dock = Source("Kitting", (6, 40), 8, 8, arrivals=180)
    shipping = Sink("Shipping", (132, 40), 8, 8)
    driver = Worker("Driver", (10, 34))
    kind = TuggerTrain if milk_run else ElectricPalletTruck
    feeder = kind("Feeder", (7, 32), capacity=4 if milk_run else 1, speed=5,
                  load_time=5, unload_time=5, dwell_time=5)
    amr = AMR("Outbound", (110, 44), speed=5, load_time=4, unload_time=4)

    for cell, y in (("Left", 64), ("Right", 16)):
        rack = ASRS(cell + " rack", (48, y), 8, 8, capacity=4, store_time=6, retrieve_time=5)
        arm = RobotArm(cell + " arm", (61, y + 3), reach=11, speed=6)
        test = Machine(cell + " test", (68, y), 8, 8, processing_time=32)
        rollers = GravityRoller(cell + " rollers", (88, y), 16, 8, capacity=3, speed=2)
        plant.add(dock, rack, test, rollers, shipping,
                  Product(cell, [dock, rack, test, rollers, shipping]))
        plant.connect(dock, rack, transporter=feeder, worker=driver)
        plant.connect(rack, test, transporter=arm)
        plant.connect(test, rollers, direct=True)
        plant.connect(rollers, shipping, transporter=amr)
    return plant


def study(out=Path("outputs/animations/material_handling")):
    runs = []
    for milk_run in (False, True):
        plant = build(milk_run)
        folder = Path(out) / ("tugger" if milk_run else "truck")
        folder.mkdir(parents=True, exist_ok=True)
        plant.save_config(folder / "plant.json")
        run = plant.run(1800, seed=42, event_log=True)
        if run.units_produced != 40 or run.stalls:
            raise RuntimeError(f"Unfinished work in {plant.name}")
        run.scenario_name = plant.name
        run.export_html(folder / "replay.html")
        run.export_report(folder / "report.html")
        run.export_csv(folder / "results")
        feeder = run.transporter_metrics.set_index("transporter").loc["Feeder"]
        print(f"{plant.name}: {feeder.trips:.0f} trips, {feeder.total_travel_distance:.0f} ft, "
              f"{run.order_metrics.on_time.sum()} of 40 totes on time")
        runs.append(run)
    export_comparison(runs, Path(out) / "comparison.html")
    return runs


if __name__ == "__main__":
    study()
