"""Conveyor roller plant. Run from the repository root with Python.

Illustrative shift, not measured factory data. Positions are lower-left corners in
feet. All times are seconds. Change the stock policy in build() for experiments.
"""
from pathlib import Path

import pandas as pd

from manufacturing_sim_s import (
    AGV, Buffer, Combiner, Costs, Forklift, Inspection, Machine, Maintenance,
    Operations, Plant, Product, ResourcePool, Sink, Source, Stock, Triangular,
    Worker, export_comparison,
)

SHIFT = 8 * 3600
PITCH = 300  # Start one set of components every five minutes.
RECIPE = {"Tube": 1, "Shaft": 1, "Bearing": 2}
COSTS = Costs(price=95, material=7, wage=28, handling=12)  # USD per roller, input, hour, vehicle-hour
POLICIES = {"late": 0, "early": 10}


def build(bearing_reorder=10):
    """Build three parallel feeder lines and a shared assembly and shipping line."""
    rules = Operations(
        stock={
            "Tube stock": Stock(initial=20, reorder_point=4, safety_stock=2, lot=16, lead_time=1200),
            "Bar stock": Stock(initial=18, reorder_point=5, safety_stock=2, lot=18, lead_time=1500),
            "Bearing bins": Stock(initial=24, reorder_point=bearing_reorder, safety_stock=2,
                                  lot=24, lead_time=1200),
        },
        maintenance={"Lathe": Maintenance(interval=7200, duration=600)},
        inspection={"Spin test": Inspection(defect=0.04, detection=1.0)},
        range_ft=15000, charge_seconds=600, chargers=1, station=(110, 40),
    )
    plant = Plant(f"Rollers · bearing reorder {bearing_reorder}", 200, 140,
                  operations=rules, distance_method="astar")

    # Heavy blanks arrive by forklift. Small bearings are carried from nearby bins.
    driver = Worker("Lift driver", (8, 98), skills=["transport"])
    machinist = Worker("Machinist", (50, 98), skills=["machining"])
    fitter = Worker("Fitter", (80, 92), skills=["deburr", "transport"])
    checker = Worker("Inspector", (39, 56), skills=["inspection", "transport"])
    assembler = Worker("Assembler", (162, 84), skills=["assembly", "transport"])
    packer = Worker("Packer", (90, 22), skills=["packing", "transport"])
    lift = Forklift("Forklift", (12, 98), speed=6)
    fleet = ResourcePool("Tug fleet", [AGV("Tug A", (98, 100), speed=5),
                                      AGV("Tug B", (122, 46), speed=5)],
                         dispatch_rule="nearest_idle")

    tubes = Source("Tube stock", (6, 114), 18, 12, arrivals=PITCH)
    bars = Source("Bar stock", (6, 80), 18, 12, arrivals=PITCH)
    bearings = Source("Bearing bins", (8, 48), 16, 10, arrivals=PITCH, batch_size=2)
    saw = Machine("Tube saw", (44, 112), 17, 14, processing_time=Triangular(55, 70, 90),
                  worker=machinist, required_skill="machining")
    lathe = Machine("Lathe", (44, 79), 17, 14, processing_time=Triangular(135, 160, 185),
                    worker=machinist, required_skill="machining")
    deburr = Machine("Deburr", (78, 80), 16, 12, processing_time=Triangular(45, 65, 90),
                     worker=fitter, required_skill="deburr")
    gauge = Machine("Gauge", (44, 47), 16, 12, processing_time=Triangular(20, 35, 50),
                    worker=checker, required_skill="inspection")
    tube_rack = Buffer("Tube rack", (106, 112), 18, 14, capacity=6)
    shaft_rack = Buffer("Shaft rack", (114, 79), 18, 14, capacity=4)
    tray = Buffer("Bearing tray", (83, 46), 18, 14, capacity=12)

    # The press consumes four distinct parts. Only a complete roller can proceed.
    press = Combiner("Press fit", (162, 78), 20, 16, processing_time=Triangular(145, 180, 220),
                     worker=assembler, required_skill="assembly", recipe=RECIPE,
                     output_product="Roller")
    test = Machine("Spin test", (162, 44), 20, 14, processing_time=95)
    pack = Machine("Pack", (98, 10), 16, 12, processing_time=Triangular(65, 85, 120),
                   worker=packer, required_skill="packing")
    dock = Buffer("Dock queue", (65, 9), 16, 14, capacity=5)
    shipping = Sink("Shipping", (8, 10), 18, 12)
    plant.add(tubes, bars, bearings, saw, lathe, deburr, gauge, tube_rack, shaft_rack,
              tray, press, test, pack, dock, shipping, driver, machinist, fitter, checker,
              assembler, packer, lift, fleet,
              Product("Tube", [tubes, saw, tube_rack, press]),
              Product("Shaft", [bars, lathe, deburr, shaft_rack, press]),
              Product("Bearing", [bearings, gauge, tray, press]),
              Product("Roller", [press, test, pack, dock, shipping]))

    for y in (34, 69, 103):
        plant.add_aisle((15, y), (188, y))
    for x in (33, 147):
        plant.add_aisle((x, 16), (x, 128))
    for start, end in [(tubes, saw), (bars, lathe), (dock, shipping)]:
        plant.connect(start, end, worker=driver, transporter=lift)
    for start, end, person in [(lathe, deburr, fitter), (deburr, shaft_rack, fitter),
                               (bearings, gauge, checker), (gauge, tray, checker),
                               (press, test, assembler), (pack, dock, packer)]:
        plant.connect(start, end, worker=person)
    for start, end in [(saw, tube_rack), (tube_rack, press), (shaft_rack, press),
                       (tray, press), (test, pack)]:
        plant.connect(start, end, pool=fleet)
    return plant


def material_balance(run):
    """Reconcile stores, issued components and assembled rollers after the line drains."""
    inventory = run.inventory
    parts = run.part_metrics
    assembled = int((parts["product"] == "Roller").sum())
    rows = []
    for product in run.plant.products:
        if product.name not in RECIPE:
            continue
        source = product.route[0].name
        policy = run.plant.operations.stock[source]
        events = inventory[inventory.source == source]
        counts = events.action.value_counts()
        received = int(counts.get("received", 0)) * policy.lot
        issued = int(counts.get("issued", 0))
        closing = int(events.stock.iloc[-1])
        used = RECIPE[product.name] * assembled
        if policy.initial + received != issued + closing or used > issued:
            raise ValueError(f"Check material balance for {product.name}")
        rows.append(dict(component=product.name, opening=policy.initial, received=received,
                         issued=issued, closing=closing, stockouts=int(counts.get("stockout", 0)),
                         assembled_into_rollers=used, unassembled=issued - used))
    balance = pd.DataFrame(rows)
    if (assembled != run.units_produced + run.units_scrapped or
            balance.unassembled.sum() != len(run.stalls)):
        raise ValueError("Check unfinished rollers or missing components before comparing shifts.")
    return balance


def plot_inventory(runs, path):
    """Plot on-hand stock, including the periods waiting for a delivery."""
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(3, 1, figsize=(11, 6), sharex=True, layout="constrained")
    for ax, source in zip(axes, runs[0].plant.operations.stock):
        for run, color, style in zip(runs, ("#b75b27", "#087970"), ("-", "--")):
            events = run.inventory.query("source == @source")
            ax.step([*events.time / 3600, SHIFT / 3600], [*events.stock, events.stock.iloc[-1]],
                    where="post", label=run.scenario_name, color=color, linestyle=style)
            stops = events[events.action == "stockout"]
            ax.scatter(stops.time / 3600, stops.stock, marker="x", color=color, zorder=3)
        ax.set_ylabel(source + "\n(pieces)")
        ax.grid(alpha=.18)
        ax.set_xlim(0, SHIFT / 3600)
    axes[0].legend(ncol=2, loc="lower left", fontsize=9)
    axes[-1].set_xlabel("Hours since shift start · × marks a release delayed by a stockout")
    fig.suptitle("Raw material on hand during the shift")
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def simulate(point, *, seed=42, event_log=False):
    """Run a shift and check that every input and roller is accounted for."""
    run = build(point).run(duration=SHIFT, seed=seed, event_log=event_log)
    return run, material_balance(run)


def main():
    output = Path("outputs")
    animations = output / "animations" / "roller_factory"
    csv = output / "csv" / "roller_factory"
    animations.mkdir(parents=True, exist_ok=True)
    runs = []
    # Reorder when on-hand reaches reorder point + two pieces of safety stock.
    for label, point in POLICIES.items():
        run, balance = simulate(point, event_log=True)
        runs.append(run)
        by_cutoff = sum(p.completion_time <= SHIFT for p in run.completed_parts)
        print(f"\n{run.scenario_name} | shipped by cutoff {by_cutoff} | "
              f"shipped after draining {run.units_produced} total | rejected {run.units_scrapped}")
        print(balance.to_string(index=False))
        run.export_csv(csv / label)
        balance.to_csv(csv / label / "material_balance.csv", index=False)
        run.export_report(animations / f"{label}_report.html", costs=COSTS)
        run.export_html(animations / f"{label}_replay.html")
    plot_inventory(runs, output / "plots" / "roller_factory_inventory.png")
    print(export_comparison(runs, animations / "comparison.html", costs=COSTS))


if __name__ == "__main__":
    main()
