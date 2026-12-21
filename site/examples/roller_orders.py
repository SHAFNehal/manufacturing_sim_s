"""Can a late seal delivery cost us the rush order?

Run from the repository root. Times, costs and distances are illustrative
(seconds, USD and feet). Each named worker represents one staffed position.
"""
from pathlib import Path

import pandas as pd

from manufacturing_sim_s import (
    AGV, Buffer, Calendar, Combiner, Costs, Forklift, Inspection, Machine, Maintenance,
    Operations, Plant, Product, ProductionOrder, ProductionPlan, Receipt, ResourcePool,
    ShiftSchedule, Sink, Source, StockItem, Triangular, Worker, export_comparison,
)

HOUR = 3600
SHIFT = 8 * HOUR
SEED = 42
COSTS = Costs(price=125, wage=28, handling=12, scrap=6)
# A 15-minute break and a half-hour meal in each shift.
WINDOWS = [(0, 7200), (8100, 14400), (16200, SHIFT)]


def build(*, seal_delivery=5400, wip_limit=36):
    """Change the first heavy-seal receipt or plant-wide physical WIP cap."""
    plan = ProductionPlan(
        orders=[
            ProductionOrder("Day", "Standard", 60, SHIFT, lot_size=10, customer="Conveyor OEM"),
            ProductionOrder("Rush", "Heavy", 12, 4 * HOUR, release=2 * HOUR, priority=5,
                            customer="Field service", lot_size=4),
            ProductionOrder("Night", "Heavy", 40, 2 * SHIFT, release=SHIFT, lot_size=5,
                            customer="Distribution"),
        ],
        # Eight opening seals cover four rush units. The rest need this delivery.
        receipts=[Receipt(seal_delivery, "Heavy Seal", 16, "HS-01"),
                  Receipt(SHIFT, "Heavy Seal", 80, "HS-02")],
    )
    rules = Operations(
        inspection={"Spin test": Inspection(0.025, 1)},
        maintenance={"Spin test": Maintenance(interval=3 * HOUR, duration=420)},
        range_ft=18000, charge_seconds=600, chargers=1, station=(172, 58),
    )
    plant = Plant("Roller orders", 240, 165,
                  production_plan=plan, operations=rules, conwip_limit=wip_limit,
                  shift_schedule=ShiftSchedule(WINDOWS, cycle_duration=SHIFT))
    lift = Forklift("Lift", (6, 6))
    driver = Worker("Driver", (12, 6))
    team = ResourcePool("Fitters", [Worker("Alex", (80, 6)), Worker("Casey", (92, 6))])
    fleet = ResourcePool("Tugs", [AGV("AGV 1", (115, 6)), AGV("AGV 2", (135, 6))])
    test = Machine("Spin test", (182, 80), 10, 10, processing_times={"Standard": 65, "Heavy": 95},
                   worker=Worker("Tester", (180, 6)))
    pack = Machine("Pack", (205, 80), 10, 10, processing_time=Triangular(35, 45, 65),
                   worker=Worker("Packer", (205, 6)))
    sink = Sink("Shipping", (226, 80), 8, 10)
    plant.add(team, fleet, test.worker, pack.worker)
    plant.connect(test, pack, direct=True)
    plant.connect(pack, sink, pool=fleet)

    # Separate lines let each size have its own route, stock and assembly recipe.
    for size, y, cycle in [("Standard", 120, 90), ("Heavy", 48, 125)]:
        tube, bar, ring, shaft, bearing, seal = [
            f"{size} {k}" for k in ("Tube", "Bar", "Ring", "Shaft", "Bearing", "Seal")]
        plan.bom[shaft] = {bar: 1, ring: 2}
        plan.bom[size] = {shaft: 1, tube: 1, bearing: 2, seal: 2}
        plan.inventory.extend([
            StockItem(shaft, "Prebuilt rack", initial=4, unit_cost=18),
            StockItem(tube, "Steel rack", initial=65, unit_cost=14 if size == "Standard" else 22),
            StockItem(bar, "Bar rack", initial=60, unit_cost=9),
            StockItem(ring, "Stores", initial=120, unit_cost=0.35),
            StockItem(bearing, "Stores", initial=30, reorder_point=10, safety_stock=4,
                      lot_size=24, lead_time=1800, lead_time_max=2700, unit_cost=4.5),
            StockItem(seal, "Stores", initial=150 if size == "Standard" else 8, unit_cost=0.8)])
        steel = Source(size + " steel", (5, y), 10, 10)
        stores = Source(size + " stores", (60, y-24), 10, 10)
        for src in (steel, stores):
            for start in (0, SHIFT):
                for a, b in WINDOWS:
                    # Stop new releases 15 minutes before handover.
                    plan.calendars.append(Calendar(src.name, start+a, start+min(b, SHIFT-900)))
        cut = Machine(size + " saw", (32, y+14), 10, 10, processing_time=Triangular(.4*cycle, .5*cycle, .7*cycle))
        turn = Machine(size + " lathe", (32, y-10), 10, 10, processing_time=Triangular(.9*cycle, cycle, 1.3*cycle))
        sub = Combiner(size + " shaft cell", (82, y), 12, 12, processing_time=Triangular(45, 55, 80),
                       recipe=plan.bom[shaft], output_product=shaft, worker=team)
        rack = Buffer(size + " rack", (110, y), 10, 10, capacity=5)
        fit = Combiner(size + " press", (140, y), 12, 12, processing_time=Triangular(.85*cycle, cycle, 1.2*cycle),
                       recipe=plan.bom[size], output_product=size, worker=team)
        plant.add(Product(tube, [steel, cut, fit]), Product(bar, [steel, turn, sub]),
                  Product(ring, [stores, sub]), Product(shaft, [sub, rack, fit]),
                  Product(bearing, [stores, fit]), Product(seal, [stores, fit]),
                  Product(size, [fit, test, pack, sink]))
        for machine in (cut, turn):
            plant.connect(steel, machine, worker=driver, transporter=lift)
        for a, b in [(cut, fit), (turn, sub), (rack, fit), (fit, test)]:
            plant.connect(a, b, pool=fleet)
        runner = Worker(size + " material handler", (76, y-22), speed=4)
        plant.connect(stores, sub, worker=runner)
        plant.connect(stores, fit, worker=runner)
        plant.connect(sub, rack, direct=True)
    return plant


def study(out=Path("outputs/roller_orders"), seed=SEED):
    """Change only the arrival of lot HS-01 and compare customer service."""
    out = Path(out)
    runs, orders = [], []
    for label, delivery in [("Planned", 5400), ("Delayed", 5 * HOUR)]:
        plant = build(seal_delivery=delivery)
        folder = out if label == "Planned" else out / "delayed"
        plant.production_plan.to_csv(folder / "inputs")
        plant.save_config(folder / "plant.json")
        result = plant.run(2 * SHIFT, seed=seed)
        if result.stalls or result.material_balance.difference.any():
            raise RuntimeError(f"Check stalled work and material balance for {label}")
        result.export_csv(folder / "results")
        result.scenario_name = f"{label} · seals at hour {delivery/HOUR:g}"
        result.export_report(folder / "report.html", costs=COSTS)
        result.export_html(folder / "replay.html")
        orders.append(result.order_metrics.assign(scenario=label, receipt_s=delivery))
        runs.append(result)

    summary = pd.concat(orders, ignore_index=True)
    summary.to_csv(out / "deliveries.csv", index=False)
    export_comparison(runs, out / "comparison.html", costs=COSTS, metrics=[
        "shipped", "on_time_units", "otif", "fill_rate", "average_wip", "cost_per_unit",
    ])
    return summary


if __name__ == "__main__":
    deliveries = study()
    print(deliveries[["scenario", "order", "requested", "completed", "on_time",
                      "rejected_units", "tardiness"]].to_string(index=False))
    print("Open outputs/roller_orders/comparison.html for synchronized replays.")
