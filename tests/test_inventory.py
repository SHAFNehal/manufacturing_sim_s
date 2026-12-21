"""Small deterministic warehouse and purchasing checks."""
from manufacturing_sim_s import (
    ASRS, Arrival, Buffer, Calendar, Combiner, Forklift, Inspection, InventoryPolicy,
    Machine, Operations, Plant, Product, ProductionOrder, ProductionPlan, Receipt, Sink,
    Source, StockAction, StockItem, Supplier, Transfer, Worker,
)


def cell(plan):
    plant = Plant("Stores", 140, 80, production_plan=plan)
    dock, out = Source("In", (2, 2), 4, 4), Sink("Out", (70, 2), 4, 4)
    plant.add(dock, out, Product("A", [dock, out]), Product("B", [dock, out]))
    plant.connect(dock, out, direct=True)
    return plant


def test_ready_fifo_confirmed_supply_and_cancellation():
    plan = ProductionPlan(inventory=[StockItem("A", "Bin"), StockItem("B", "Bin", 1)],
                          injections=[Arrival(0, "A"), Arrival(1, "B")])
    assert cell(plan).run(10).units_produced == 1
    plan.inventory_policy = [InventoryPolicy(dispatch="fifo")]
    run = cell(plan).run(10)
    assert not run.units_produced and set(run.input_log.blocked_by) == {"A"}
    plan = ProductionPlan(inventory=[StockItem("A", "Bin", lot_size=5, lead_time=4)],
                          receipts=[Receipt(1, "A", 5, supply="confirmed")],
                          injections=[Arrival(2, "A")])
    run = cell(plan).run(10)
    assert run.stock_balance.iloc[0].closing == 4 and len(run.deliveries) == 1
    plan = ProductionPlan(inventory=[StockItem("A", "Bin", 1)],
                          orders=[ProductionOrder("Drop", "A", 1, 10),
                                  ProductionOrder("Keep", "A", 1, 10, release=1)],
                          calendars=[Calendar("In", 5, 10)],
                          stock_actions=[StockAction(2, "cancel", order="Drop")])
    run = cell(plan).run(10)
    assert run.genealogy.order.tolist() == ["Keep"]
    assert run.order_metrics.status.tolist() == ["cancelled", "fulfilled"]
    assert run.stock_balance.iloc[0].reserved == 0
    assert run.planning_metrics["fill_rate"] == 1 and not run.planning_metrics["pending_releases"]


def test_lot_controls_and_supplier_metrics(tmp_path):
    plan = ProductionPlan(inventory=[StockItem("A", "Bin", 2, rotation="fefo")],
                          receipts=[Receipt(1, "A", 2, "short", expires=6)],
                          injections=[Arrival(2, "A")], stock_actions=[
                              StockAction(3, "quarantine", "A", quantity=2, lot="opening"),
                              StockAction(4, "clear", "A", quantity=1),
                              StockAction(5, "discard", "A", quantity=1),
                              StockAction(7, "count", "A", quantity=4),
                              StockAction(8, "count", "A", quantity=3)])
    run = cell(ProductionPlan.from_csv(plan.to_csv(tmp_path))).run(10)
    assert run.genealogy.stock_lot.tolist() == ["short"]
    b = run.stock_balance.iloc[0]
    assert (b.closing, b.expired, b.discard, b.gain, b.loss) == (3, 1, 1, 3, 1)
    assert not run.material_balance.difference.any()
    plan = ProductionPlan(inventory=[StockItem("A", "Bin", lot_size=4, lead_time=2, supplier="S")],
                          suppliers=[Supplier("S", reliability=0, delay=2, fill_rate=.5)],
                          injections=[Arrival(0, "A")])
    run = cell(plan).run(10, seed=4)
    assert run.parts[0].created_time == 4
    assert run.supplier_metrics.iloc[0].fill_rate == .5 and run.supplier_metrics.iloc[0].otif == 0


def test_physical_transfer(tmp_path):
    plan = ProductionPlan(inventory=[
        StockItem("A", "Line", storage="Feed"),
        StockItem("A", "Main", 1, storage="Rack", picker="Lee", pick_time=3)],
        transfers=[Transfer(1, "A", "Main", "Line", 1)], injections=[Arrival(0, "A")])
    plant = cell(plan)
    rack = ASRS("Rack", (4, 40), 4, 4, capacity=1, retrieve_time=2)
    feed = Buffer("Feed", (24, 40), 4, 4, capacity=1)
    lee = Worker("Lee", (5.25, 41.25))
    plant.connect(rack, feed, transporter=Forklift("Lift", (4, 38), speed=5), worker=lee)
    run = Plant.load_config(plant.save_config(tmp_path/"warehouse.json")).run(20)
    assert run.parts[0].created_time == 10
    assert run.stock_balance.transfer_in.sum() == run.stock_balance.transfer_out.sum() == 1
    assert run.transporter_metrics.iloc[0].trips == 1
    assert run.worker_metrics.iloc[0].active_time == 7
    assert not run.material_balance.difference.any()

    # The rack reservation expires while the single feeder slot is occupied.
    plan.inventory = [StockItem("A", "Line", 1, storage="Feed"),
                      StockItem("A", "Main", 1, storage="Rack", expires=3)]
    plan.injections = [Arrival(5, "A")]
    run = plant.run(20)
    assert run.stock_transfers.iloc[0].status == "expired"
    assert run.stock_balance.expired.sum() == 1 and not run.material_balance.difference.any()


def test_rejection_dispositions_and_finished_stock():
    plan = ProductionPlan(orders=[ProductionOrder("O", "Kit", 3, 100)],
                          bom={"Kit": {"A": 1, "B": 1}},
                          inventory=[StockItem(i, "Store", 3, unit_cost=2) for i in "AB"] + [StockItem("Kit", "Ship")])
    plant = Plant("Kit", 100, 40, production_plan=plan, conwip_limit=2,
                  operations=Operations(inspection={"Check": Inspection(1, 1)}))
    src = Source("In", (2, 2), 4, 4)
    machine = Machine("Check", (25, 2), 4, 4, processing_time=2)
    fit = Combiner("Fit", (45, 2), 4, 4, recipe=plan.bom["Kit"], output_product="Kit", processing_time=2)
    out = Sink("Out", (70, 2), 4, 4)
    plant.add(src, machine, fit, out, Product("A", [src, machine, fit]),
              Product("B", [src, fit]), Product("Kit", [fit, out]))
    for a, b in [(src, machine), (machine, fit), (src, fit), (fit, out)]:
        plant.connect(a, b, direct=True)
    for action in ("hold", "quarantine", "return", "scrap"):
        plan.inventory_policy = [InventoryPolicy(rejected_kit=action)]
        run = plant.run(100)
        assert not run.material_balance.difference.any()
        assert len(run.dispositions) == (1 if action == "hold" else 3)
        assert not run.stock_balance.reserved.sum()
        if action in ("return", "quarantine"):
            assert run.economics()["materials"] == 6
        assert bool(run.stalls) == (action == "hold")
        assert run.stock_balance.quarantined.sum() == (3 if action == "quarantine" else 0)
    plan.receipts = [Receipt(0, "Kit", 3)]
    run = plant.run(100)
    assert run.units_produced == 3 and run.stock_balance.shipped.sum() == 3


def test_capacity_wait_and_expired_reservation():
    plan = ProductionPlan(inventory=[StockItem("A", "Bin", 1, storage="Shelf")],
                          receipts=[Receipt(1, "A", 1, "next")], injections=[Arrival(3, "A")])
    plant = cell(plan)
    plant.add(Buffer("Shelf", (20, 40), 4, 4, capacity=1))
    run = plant.run(10)
    assert run.deliveries.iloc[0].putaway == 3
    assert run.stock_balance.iloc[0].closing == 1
    plan = ProductionPlan(inventory=[StockItem("A", "Bin", 1, expires=2), StockItem("B", "Bin", 1)],
                          injections=[Arrival(0, "A"), Arrival(1, "B")],
                          calendars=[Calendar("In", 4, 6), Calendar("In", 9, 10)],
                          receipts=[Receipt(7, "A", 1, "fresh")])
    plant = cell(plan)
    plant.conwip_limit = 1
    run = plant.run(10)
    assert [(p.product.name, p.created_time) for p in run.parts] == [("B", 4), ("A", 9)]
    assert run.parts[1].attributes["stock_lot"] == "fresh"
    assert not run.material_balance.difference.any()
