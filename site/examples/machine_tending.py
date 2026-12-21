"""Can one operator cover two CNC spindles? All times in seconds and lengths in feet."""
from pathlib import Path

from manufacturing_sim_s import (
    Arrival, CNC, FailureProfile, Gauge, Machine, MachineCycle, Maintenance,
    Operations, Packer, Plant, Product, ProductionPlan, Sink, Source, StockItem,
    Worker, export_comparison,
)


def build(unattended=True):
    plan = ProductionPlan(
        inventory=[StockItem("Bracket", "Blanks", 8, unit_cost=5),
                   StockItem("Carton", "Packing", 2, lot_size=2, lead_time=12, unit_cost=1)],
        injections=[Arrival(0, "Bracket", 8)],
    )
    plant = Plant("Machine tending", 145, 60, production_plan=plan,
                  operations=Operations(maintenance={"CNC": Maintenance(60, 4)}))
    lee = Worker("Lee", (33.25, 23.25), skills=["machining"])
    pat = Worker("Pat", (34, 42), skills=["service"])
    source = Source("Blanks", (5, 20), 6, 6)
    mill = Machine("CNC", (30, 20), 8, 8, capacity=2, processing_time=2,
                   equipment=CNC(cuts="drill:8,finish:6", magazine=2, tool_life=3,
                                 tool_change=1, replacement_time=3),
                   worker=lee, required_skill="machining",
                   cycle=MachineCycle(load_time=2, unload_time=1, unattended=unattended,
                                      clean_every=2, clean_time=2, technician="Pat"),
                   failure_profile=FailureProfile(45, 5, repair_worker=pat, required_skill="service"))
    gauge = Machine("Gauge", (65, 20), 6, 6, processing_time=2,
                    equipment=Gauge(nominal=20, tolerance=.05, drift=.01,
                                    calibrate_every=4, calibration_time=3),
                    cycle=MachineCycle(technician="Pat"))
    pack = Machine("Packing", (95, 20), 8, 8, processing_time=3,
                   equipment=Packer(pack_size=2), cycle=MachineCycle(consumable="Carton"))
    sink = Sink("Ship", (125, 20), 6, 6)
    route = [source, mill, gauge, pack, sink]
    plant.add(lee, pat, Product("Bracket", route))
    for start, end in zip(route, route[1:]):
        plant.connect(start, end, direct=True)
    return plant


if __name__ == "__main__":
    folder = Path("outputs/animations/machine_tending")
    runs = []
    for name, unattended in (("Attended", False), ("Unattended", True)):
        path = folder / name
        path.mkdir(parents=True, exist_ok=True)
        model = Plant.load_config(build(unattended).save_config(path / "plant.json"))
        run = model.run(240, seed=42)
        run.scenario_name = name
        runs.append(run)
        assert not run.material_balance.difference.any() and run.units_produced == 8
        run.export_csv(path / "tables")
        run.export_report(path / "report.html")
        run.export_html(path / "replay.html")
        labor = run.worker_metrics.set_index("worker").loc["Lee", "operating_machine_time"]
        last = max(part.completion_time for part in run.completed_parts)
        print(f"{name}: {run.units_produced} shipped, last at {last:.2f} s, Lee worked {labor:.2f} s on machines")
    export_comparison(runs, folder / "comparison.html")
