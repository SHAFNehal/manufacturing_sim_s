"""A production challenge, a replicated comparison and a synchronized replay."""
from manufacturing_sim_s import (
    AGV, Batch, Costs, Inspection, KanbanLoop, Machine, Maintenance, Operations,
    Order, Plant, Product, Sink, Source, Stock, Target, Uniform, export_comparison,
)


def build(name, batch_size):
    rules = Operations(
        orders=[Order("Standard", "Plate", 12, due=400),
                Order("Rush", "Plate", 4, due=120, priority=5)],
        stock={"Stores": Stock(initial=6, reorder_point=1, safety_stock=1, lot=6, lead_time=45)},
        batches={"Oven": Batch(batch_size, batch_size)},
        maintenance={"Oven": Maintenance(interval=120, duration=18)},
        inspection={"Oven": Inspection(defect=0.06, detection=0.95)},
        range_ft=350, charge_seconds=20, chargers=1,
    )
    plant = Plant(name, 110, 48, operations=rules, conwip_limit=8)
    source = Source("Stores", (5, 18), 12, 10)
    oven = Machine("Oven", (44, 16), 15, 14, processing_time=Uniform(24, 32),
                   queue_discipline="PRIORITY")
    sink = Sink("Dispatch", (74, 32), 14, 10)
    inbound = AGV("Feed", (6, 5), speed=12)
    outbound = AGV("Ship", (44, 5), speed=12)
    plant.add(source, oven, sink, inbound, outbound, Product("Plate", [source, oven, sink]),
              KanbanLoop(source, oven, cards=8))
    plant.connect(source, oven, transporter=inbound)
    plant.connect(oven, sink, transporter=outbound)
    return plant


if __name__ == "__main__":
    baseline = build("Two per cycle", 2)
    redesign = build("Four per cycle", 4)
    groups = [p.run_replications(5, duration=600, seed=42, event_log=True)
              for p in (baseline, redesign)]
    run = groups[1].results[0]
    costs = Costs(price=18, purchase=12000, wage=28)
    challenge = [Target("units_produced", ">=", 14, points=6),
                 Target("cost_per_unit", "<=", 8, points=4),
                 Target("vehicles", "<=", 2, points=0, required=True),
                 Target("unfinished", "==", 0, points=0, required=True)]
    print(run.order_metrics.to_string(index=False))
    print(run.oee({"Oven": 24}).to_string(index=False))
    print(run.export_html("outputs/animations/operations.html"))
    print(run.export_report("outputs/animations/report.html", costs=costs,
                            ideal_cycles={"Oven": 24}, targets=challenge))
    print(export_comparison(groups, costs=costs))
