"""Compare the labor needed for two simultaneous jobs on a two-slot CNC cell."""

from manufacturing_sim_s import (
    Arrival, CNC, Machine, MachineCycle, Plant, Product, ProductionPlan, Sink, Source, Worker,
)


def run_cell(unattended, fixture=""):
    plan = ProductionPlan(injections=[Arrival(0, "Bracket", 2)])
    plant = Plant("Two spindles", 80, 40, production_plan=plan)
    source = Source("Blanks", (1, 1), 4, 4)
    lee = Worker("Lee", (22.25, 2.25), skills=["machining"])
    cell = Machine("Cell", (21, 1), 4, 4, capacity=2, worker=lee,
                   required_skill="machining", processing_time=0,
                   equipment=CNC(cuts="drill:5,finish:3"),
                   cycle=MachineCycle(load_time=1, unload_time=1,
                                      unattended=unattended, fixture=fixture))
    sink = Sink("Ship", (50, 1), 4, 4)
    plant.add(lee, Product("Bracket", [source, cell, sink]))
    plant.connect(source, cell, direct=True)
    plant.connect(cell, sink, direct=True)
    return plant.run(25, seed=42)


def summarize(run):
    return {"shipped": run.units_produced,
            "last_shipment_s": max(p.completion_time for p in run.completed_parts),
            "operator_s": float(run.worker_metrics.iloc[0].operating_machine_time),
            "processing_s": float(run.machine_metrics.iloc[0].processing_time)}


if __name__ == "__main__":
    for label, model in (("Attended", run_cell(False)),
                         ("Unattended", run_cell(True)),
                         ("One fixture", run_cell(True, "Jig"))):
        print(label, summarize(model))
