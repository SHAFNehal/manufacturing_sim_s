"""Supply a machining cell from a rack and check the closing stock by location."""
from pathlib import Path

from manufacturing_sim_s import (
    ASRS, Arrival, Buffer, Forklift, Machine, Plant, Product, ProductionPlan,
    Receipt, Sink, Source, StockAction, StockItem, Supplier, Transfer, Worker,
)


def build():
    """All times are seconds. The first account is the line's issue location."""
    plan = ProductionPlan(
        inventory=[
            StockItem("Blank", "Line", storage="Feed", unit_cost=5),
            StockItem("Blank", "Stores", initial=2, storage="Rack", unit_cost=5,
                      rotation="fefo", picker="Lee", pick_time=3, lot_size=4,
                      lead_time=20, supplier="Foundry", shelf_life=600),
        ],
        suppliers=[Supplier("Foundry", reliability=0, delay=10, fill_rate=0.75)],
        receipts=[Receipt(5, "Blank", 2, "short-life", location="Stores",
                          expires=90, supplier="Foundry", supply="confirmed")],
        stock_actions=[
            StockAction(1, "quarantine", "Blank", "Stores", 1, lot="opening"),
            StockAction(25, "clear", "Blank", "Stores", 1),
            StockAction(100, "count", "Blank", "Stores", 2),
        ],
        transfers=[Transfer(10, "Blank", "Stores", "Line", 2),
                   Transfer(35, "Blank", "Stores", "Line", 2)],
        injections=[Arrival(0, "Blank", 4)],
    )
    plant = Plant("Blank replenishment", 100, 60, production_plan=plan)
    rack = ASRS("Rack", (5, 40), 4, 4, capacity=8, retrieve_time=2)
    feed = Buffer("Feed", (25, 40), 4, 4, capacity=2)
    lee = Worker("Lee", (6, 41))
    plant.connect(rack, feed, transporter=Forklift("Lift", (5, 38), speed=5), worker=lee)
    source = Source("In", (25, 15), 4, 4)
    mill = Machine("Mill", (50, 15), 6, 6, processing_time=8)
    sink = Sink("Out", (80, 15), 4, 4)
    plant.add(Product("Blank", [source, mill, sink]))
    plant.connect(source, mill, direct=True)
    plant.connect(mill, sink, direct=True)
    return plant


if __name__ == "__main__":
    folder = Path("outputs/animations/warehouse")
    folder.mkdir(parents=True, exist_ok=True)
    model = build()
    model.production_plan.to_csv(folder / "inputs")
    result = Plant.load_config(model.save_config(folder / "plant.json")).run(120, seed=42)
    assert not result.material_balance.difference.any()
    result.export_csv(folder / "results")
    result.export_report(folder / "report.html")
    result.export_html(folder / "replay.html")
    print(result.stock_balance.to_string(index=False))
    print(result.supplier_metrics.to_string(index=False))
    print(f"{result.units_produced} parts shipped. See {folder} for the replay and report.")
