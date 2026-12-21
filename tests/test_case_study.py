"""Fast published-case regression. The full 5,040 schedules run via Case_1/benchmark.py."""
from pathlib import Path
from runpy import run_path


def test_cai_assembly_benchmark():
    model = run_path(str(Path(__file__).resolve().parents[1] / "case study" / "Case_1" / "benchmark.py"))
    run, checks = model["compare_example"]()
    assert len(checks) == 16
    assert [row for row in checks if row["difference"]] == []
    assert not run.material_balance.difference.any()
    assert len(run.completed_parts) == 3 and not run.stalls
    # Exercise both empty-factory splits and additional simultaneous batches.
    jobs = tuple(model["TIMES"])
    for split in range(len(jobs)+1):
        seq = jobs[:split], jobs[split:]
        _, arrivals, finishes = model["simulate"](seq)
        assert (arrivals, finishes) == model["recurrence"](seq)


def test_liu_yang_flexsim_shift():
    case = Path(__file__).resolve().parents[1] / "case study" / "Case_2"
    model = run_path(str(case / "benchmark.py"))
    lines = model["inputs"]()
    run = model["simulate"](lines)
    totals, stations = model["compare"](run, lines)
    assert run.elapsed_time == 27000 and len(stations) == 43
    assert totals.simulated.tolist() == [403, 608, 300, 447]
    assert totals.simulated.equals(totals.independent)
    assert totals.difference.tolist() == [0, 0, 0, -162]  # Preserve the documented packaging gap.
    assert (totals.calculated_balance_pct.round(2) == totals.published_balance_pct).all()
    assert (stations.simulated_pct - stations.independent_pct).abs().max() < 1e-7
    assert stations.loc[stations.line != "Packaging", "gap_pp"].abs().max() < .07
    assert run.buffer_metrics.maximum_occupancy.max() < 1000
    assert run.machine_metrics.blocked_time.sum() == 0

    # Dedicated operators begin at the station centers. At cutoff each one's
    # labor must match its own machine, including the unfinished cycle.
    from manufacturing_sim_s import Machine, ManualStation, Plant, Worker
    from manufacturing_sim_s.engine import SimulationEngine

    plant = Plant.load_config(case / "plant.json")
    for station in [c for c in plant.components if isinstance(c, Machine)]:
        x, y = station.center
        station.worker = Worker("Operator " + station.name, (x - .75, y - .75))
        station.equipment = ManualStation()
        plant.add(station.worker)
    plant.validate()
    engine = SimulationEngine(plant, model["SHIFT"], seed=42, record_traces=False)
    engine.step_until(model["SHIFT"])
    staffed = engine.build_result()
    labor = staffed.worker_metrics.set_index("worker")
    assert len(labor) == 43
    assert model["compare"](staffed, lines)[0].simulated.equals(totals.simulated)
    for row in staffed.machine_metrics.itertuples():
        worker = labor.loc["Operator " + row.machine]
        assert abs(worker.operating_machine_time - row.processing_time) < 1e-7
        assert abs(worker.active_time - row.processing_time) < 1e-7
