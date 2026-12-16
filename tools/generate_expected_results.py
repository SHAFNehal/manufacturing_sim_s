"""Execute lab model cells and store measured instructor KPI expectations."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

import generate_labs


ROOT = Path(__file__).resolve().parents[1]


def _range(value: float, stochastic: bool) -> dict[str, float]:
    value = float(value)
    if not stochastic:
        return {"minimum": value, "maximum": value}
    margin = max(abs(value) * 0.20, 1e-9)
    return {"minimum": value - margin, "maximum": value + margin}


def main() -> None:
    target_dir = ROOT / "instructor" / "expected_results"
    target_dir.mkdir(parents=True, exist_ok=True)
    for index, (_, title, _, code, _, interpretation) in enumerate(generate_labs.LABS, start=1):
        print(f"MEASURE Lab {index}", flush=True)
        namespace = {
            "output_root": ROOT / "outputs",
            "display": lambda *args, **kwargs: None,
        }
        exec(generate_labs.IMPORTS, namespace)
        exec(code, namespace)
        result = namespace["result"]
        stochastic = index in {7, 8}
        expected_kpis = {
            "units_produced": _range(result.units_produced, stochastic),
            "scheduled_throughput_units_per_hour": _range(
                result.throughput_scheduled, stochastic
            ),
            "average_lead_time_seconds": _range(result.average_lead_time, stochastic),
            "average_waiting_time_seconds": _range(result.average_waiting_time, stochastic),
            "total_material_travel_feet": _range(
                result.total_material_travel_distance, stochastic
            ),
            "average_wip": _range(result.average_wip, stochastic),
            "maximum_wip": _range(result.maximum_wip, stochastic),
        }
        payload = {
            "lab": index,
            "title": title,
            "seed": 4380,
            "scheduled_duration_seconds": result.scheduled_duration,
            "expected_kpis": expected_kpis,
            "likely_bottleneck": result.likely_bottleneck,
            "bottleneck_evidence": result.bottleneck_analysis().to_dict(orient="records"),
            "bottleneck_interpretation": interpretation,
            "common_mistakes": [
                "Changing more than the permitted experimental factors",
                "Confusing scheduled and elapsed throughput",
                "Inferring a bottleneck from utilization alone",
                "Ignoring empty travel, resource waiting, or Buffer blocking",
            ],
        }
        replication_statistics = {
            label: namespace[name].summary.to_dict(orient="records")
            for label, name in (
                ("Normal variability", "normal_reps"),
                ("Exponential variability", "exponential_reps"),
            )
            if name in namespace
        }
        if "evidence" in namespace:
            payload["study_evidence"] = namespace["evidence"]
        if index == 15:
            replication_statistics.update({
                group.results[0].scenario_name: group.summary.to_dict(orient="records")
                for group in namespace["groups"]
            })
        if replication_statistics:
            payload["replication_statistics"] = replication_statistics
        if index == 7:
            payload["deterministic_baseline"] = {
                "units_produced": namespace["baseline"].units_produced,
                "scheduled_throughput": namespace["baseline"].throughput_scheduled,
                "average_lead_time": namespace["baseline"].average_lead_time,
                "average_waiting_time": namespace["baseline"].average_waiting_time,
            }
        (target_dir / f"lab_{index:02d}.json").write_text(
            json.dumps(payload, indent=2), encoding="utf-8"
        )
        plt.close("all")


if __name__ == "__main__":
    main()
