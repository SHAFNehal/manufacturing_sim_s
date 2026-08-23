"""Structured results, exports, replications, and scenario comparisons."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd

from .components import Buffer, Machine, Sink, Source, Worker


class SimulationResult:
    """The structured output from one :meth:`Plant.run` call."""

    def __init__(
        self,
        *,
        plant: Any,
        scheduled_duration: float,
        elapsed_time: float,
        seed: int | None,
        parts: list[Any],
        completed_parts: list[Any],
        scrapped_parts: list[Any],
        metrics: Any,
        event_log_enabled: bool,
        simpy_environment: Any,
        simpy_resources: dict[str, Any],
    ) -> None:
        self.plant = plant
        self.scenario_name = plant.name
        self.scheduled_duration = float(scheduled_duration)
        self.elapsed_time = float(elapsed_time)
        self.seed = seed
        self.parts = parts
        self.completed_parts = completed_parts
        self.scrapped_parts = scrapped_parts
        self._metrics = metrics
        self.event_log_enabled = event_log_enabled
        self._simpy_environment = simpy_environment
        self._simpy_resources = simpy_resources

    @property
    def simpy_environment(self) -> Any:
        """Return the completed underlying SimPy Environment for advanced inspection."""
        return self._simpy_environment

    @property
    def simpy_resources(self) -> dict[str, Any]:
        """Return categorized underlying SimPy resources for advanced inspection."""
        return self._simpy_resources

    @property
    def units_produced(self) -> int:
        """Number of good units that physically reached a Sink."""
        return len(self.completed_parts)

    @property
    def throughput_scheduled(self) -> float:
        """Good units per scheduled hour, using the arrival window."""
        hours = self.scheduled_duration / 3600
        return self.units_produced / hours if hours else 0.0

    @property
    def throughput_elapsed(self) -> float:
        """Good units per elapsed hour, including WIP drain time."""
        hours = self.elapsed_time / 3600
        return self.units_produced / hours if hours else 0.0

    @property
    def throughput(self) -> float:
        """Alias for scheduled throughput in units/hour."""
        return self.throughput_scheduled

    @property
    def average_lead_time(self) -> float:
        """Mean Source creation-to-Sink arrival time for good units."""
        return _mean([part.lead_time for part in self.completed_parts])

    @property
    def average_waiting_time(self) -> float:
        """Mean wait for Machines, labor, transport, and downstream space."""
        return _mean([part.waiting_time for part in self.completed_parts])

    @property
    def average_processing_time(self) -> float:
        """Mean processing time per completed Part."""
        return _mean([part.processing_time for part in self.completed_parts])

    @property
    def average_transport_time(self) -> float:
        """Mean loaded transport time per completed Part."""
        return _mean([part.transport_time for part in self.completed_parts])

    @property
    def total_material_travel_distance(self) -> float:
        """Total loaded travel distance of all Parts, in feet."""
        return float(sum(part.travel_distance for part in self.parts))

    @property
    def travel_distance_per_unit(self) -> float:
        """Total material travel divided by good Units Produced."""
        return (
            self.total_material_travel_distance / self.units_produced
            if self.units_produced
            else 0.0
        )

    @property
    def average_wip(self) -> float:
        """Exact time-weighted average work in process."""
        return self._metrics.wip.average(self.elapsed_time)

    @property
    def maximum_wip(self) -> int:
        """Largest instantaneous WIP observed."""
        return int(self._metrics.wip.maximum)

    @property
    def units_scrapped(self) -> int:
        """Number of Parts removed by ScrapRoute decisions."""
        return len(self.scrapped_parts)

    @property
    def scrap_rate(self) -> float:
        """Scrapped Parts divided by all terminal Parts."""
        total = self.units_produced + self.units_scrapped
        return self.units_scrapped / total if total else 0.0

    @property
    def average_scrap_system_time(self) -> float:
        """Mean creation-to-scrap time for scrapped Parts, in seconds.

        Example: ``result.average_scrap_system_time`` reports quality-loss
        exposure separately from good-unit lead time.
        """
        return _mean([part.scrap_system_time for part in self.scrapped_parts])

    @property
    def units_by_sink(self) -> dict[str, int]:
        """Units Produced grouped by Sink."""
        output: dict[str, int] = {}
        for part in self.completed_parts:
            output[part.current_location.name] = output.get(part.current_location.name, 0) + 1
        return output

    @property
    def units_by_product(self) -> dict[str, int]:
        """Units Produced grouped by Product."""
        output: dict[str, int] = {}
        for part in self.completed_parts:
            output[part.product.name] = output.get(part.product.name, 0) + 1
        return output

    @property
    def headline_metrics(self) -> pd.DataFrame:
        """Return headline KPIs as a two-column DataFrame."""
        rows = [
            ("Units Produced", self.units_produced, "units"),
            ("Scheduled Throughput", self.throughput_scheduled, "units/hour"),
            ("Elapsed Throughput", self.throughput_elapsed, "units/hour"),
            ("Average Lead Time", self.average_lead_time, "seconds"),
            ("Average Waiting Time", self.average_waiting_time, "seconds"),
            ("Average Processing Time", self.average_processing_time, "seconds"),
            ("Average Transport Time", self.average_transport_time, "seconds"),
            ("Total Material Travel Distance", self.total_material_travel_distance, "feet"),
            ("Travel Distance per Unit", self.travel_distance_per_unit, "feet/unit"),
            ("Average WIP", self.average_wip, "parts"),
            ("Maximum WIP", self.maximum_wip, "parts"),
            ("Units Scrapped", self.units_scrapped, "units"),
            ("Scrap Rate", self.scrap_rate, "fraction"),
            ("Average Scrap System Time", self.average_scrap_system_time, "seconds"),
            ("Scheduled Duration", self.scheduled_duration, "seconds"),
            ("Elapsed Simulation Time", self.elapsed_time, "seconds"),
        ]
        return pd.DataFrame(rows, columns=["metric", "value", "unit"])

    @property
    def machine_metrics(self) -> pd.DataFrame:
        """Return utilization, queue, and state accounting for every Machine."""
        rows: list[dict[str, Any]] = []
        machines = {
            item.name: item for item in self.plant.components if isinstance(item, Machine)
        }
        for name, values in self._metrics.machines.items():
            machine = machines[name]
            capacity_time = self.elapsed_time * machine.capacity
            unassigned = max(
                0.0,
                capacity_time
                - values.processing_time
                - values.blocked_time
                - values.waiting_for_worker_time,
            )
            post_window = max(0.0, self.elapsed_time - self.scheduled_duration) * machine.capacity
            idle = min(unassigned, post_window)
            starved = max(0.0, unassigned - idle)
            rows.append(
                {
                    "machine": name,
                    "capacity": machine.capacity,
                    "processing_time": values.processing_time,
                    "blocked_time": values.blocked_time,
                    "starved_time": starved,
                    "waiting_for_worker_time": values.waiting_for_worker_time,
                    "idle_time": idle,
                    "scheduled_utilization": values.processing_time
                    / (self.scheduled_duration * machine.capacity),
                    "elapsed_utilization": values.processing_time / capacity_time
                    if capacity_time
                    else 0.0,
                    "average_queue_length": values.queue.average(self.elapsed_time),
                    "maximum_queue_length": int(values.queue.maximum),
                    "average_queue_waiting_time": _mean(values.queue_waits),
                }
            )
        return pd.DataFrame(rows)

    @property
    def worker_metrics(self) -> pd.DataFrame:
        """Return distance, time, utilization, and idle time for Workers."""
        rows = []
        for name, values in self._metrics.workers.items():
            rows.append(
                {
                    "worker": name,
                    "empty_travel_distance": values.empty_distance,
                    "loaded_travel_distance": values.loaded_distance,
                    "total_travel_distance": values.empty_distance + values.loaded_distance,
                    "travel_time": values.travel_time,
                    "operating_machine_time": values.operating_time,
                    "active_time": values.active_time,
                    "active_utilization": values.active_time / self.elapsed_time
                    if self.elapsed_time
                    else 0.0,
                    "idle_time": max(0.0, self.elapsed_time - values.active_time),
                }
            )
        return pd.DataFrame(rows)

    @property
    def transporter_metrics(self) -> pd.DataFrame:
        """Return Forklift and AGV motion and reservation utilization."""
        rows = []
        for name, values in self._metrics.transporters.items():
            rows.append(
                {
                    "transporter": name,
                    "empty_travel_distance": values.empty_distance,
                    "loaded_travel_distance": values.loaded_distance,
                    "total_travel_distance": values.empty_distance + values.loaded_distance,
                    "travel_time": values.travel_time,
                    "active_motion_utilization": values.active_motion_time / self.elapsed_time
                    if self.elapsed_time
                    else 0.0,
                    "reserved_utilization": values.reserved_time / self.elapsed_time
                    if self.elapsed_time
                    else 0.0,
                }
            )
        return pd.DataFrame(rows)

    @property
    def buffer_metrics(self) -> pd.DataFrame:
        """Return time-weighted occupancy and full-time metrics for Buffers."""
        rows = []
        for name, values in self._metrics.buffers.items():
            rows.append(
                {
                    "buffer": name,
                    "average_occupancy": values.occupancy.average(self.elapsed_time),
                    "maximum_occupancy": int(values.occupancy.maximum),
                    "percentage_time_full": 100 * values.occupancy.full_area / self.elapsed_time
                    if self.elapsed_time
                    else 0.0,
                    "average_waiting_time": _mean(values.waits),
                }
            )
        return pd.DataFrame(rows)

    @property
    def source_metrics(self) -> pd.DataFrame:
        """Return batch, release, and actual product-mix counts by Source."""
        rows = []
        for name, values in self._metrics.sources.items():
            row: dict[str, Any] = {
                "source": name,
                "units_released": values.units_released,
                "batches_released": values.batches_released,
            }
            row.update({f"product_{key}": value for key, value in values.product_mix.items()})
            rows.append(row)
        return pd.DataFrame(rows)

    @property
    def product_metrics(self) -> pd.DataFrame:
        """Return major KPIs grouped by Product."""
        rows = []
        for product in self.plant.products:
            completed = [part for part in self.completed_parts if part.product is product]
            all_parts = [part for part in self.parts if part.product is product]
            scrapped = [part for part in self.scrapped_parts if part.product is product]
            units = len(completed)
            rows.append(
                {
                    "product": product.name,
                    "units_produced": units,
                    "throughput_scheduled": units / (self.scheduled_duration / 3600),
                    "throughput_elapsed": units / (self.elapsed_time / 3600)
                    if self.elapsed_time
                    else 0.0,
                    "average_lead_time": _mean([part.lead_time for part in completed]),
                    "average_waiting_time": _mean([part.waiting_time for part in completed]),
                    "average_processing_time": _mean(
                        [part.processing_time for part in completed]
                    ),
                    "average_transport_time": _mean(
                        [part.transport_time for part in completed]
                    ),
                    "total_travel_distance": sum(part.travel_distance for part in all_parts),
                    "travel_distance_per_unit": sum(part.travel_distance for part in all_parts)
                    / units
                    if units
                    else 0.0,
                    "average_wip": _product_wip_area(all_parts) / self.elapsed_time
                    if self.elapsed_time
                    else 0.0,
                    "maximum_wip": _maximum_product_wip(all_parts),
                    "units_scrapped": len(scrapped),
                    "average_scrap_system_time": _mean(
                        [part.scrap_system_time for part in scrapped]
                    ),
                }
            )
        return pd.DataFrame(rows)

    @property
    def part_metrics(self) -> pd.DataFrame:
        """Return one row per Part with terminal and accumulated values."""
        return pd.DataFrame(
            [
                {
                    "part_id": part.part_id,
                    "product": part.product.name,
                    "created_time": part.created_time,
                    "completion_time": part.completion_time,
                    "scrapped_time": part.scrapped_time,
                    "scrap_system_time": part.scrap_system_time,
                    "current_location": part.current_location.name,
                    "lead_time": part.lead_time,
                    "waiting_time": part.waiting_time,
                    "processing_time": part.processing_time,
                    "transport_time": part.transport_time,
                    "travel_distance": part.travel_distance,
                    "scrap_reason": part.scrap_reason,
                }
                for part in self.parts
            ]
        )

    @property
    def event_log(self) -> pd.DataFrame:
        """Return event-level data when ``event_log=True`` was used."""
        if not self.event_log_enabled:
            return pd.DataFrame()
        return pd.DataFrame(self._metrics.event_log)

    @property
    def from_to_matrix(self) -> pd.DataFrame:
        """Return From, To, Product, Trips, and distance movement data."""
        rows = []
        for (origin, destination, product), values in self._metrics.flow.items():
            rows.append(
                {
                    "From": origin,
                    "To": destination,
                    "Product": product,
                    "Trips": int(values["trips"]),
                    "Distance per Trip": values["distance_per_trip"],
                    "Total Distance": values["total_distance"],
                }
            )
        return pd.DataFrame(rows)

    def part_history(self, part_id: str) -> pd.DataFrame:
        """Return the complete ordered history for one Part identifier."""
        matches = [part for part in self.parts if part.part_id == part_id]
        if not matches:
            raise KeyError(f"No Part has id {part_id!r}.")
        return pd.DataFrame(matches[0].history)

    def report(self) -> pd.DataFrame:
        """Print a beginner-friendly KPI table and return its DataFrame."""
        frame = self.headline_metrics
        print(f"Simulation Report: {self.scenario_name}")
        print(frame.to_string(index=False, formatters={"value": lambda value: f"{value:,.3f}"}))
        return frame

    def dataframes(self) -> dict[str, pd.DataFrame]:
        """Return every standard table using stable export names."""
        frames = {
            "headline": self.headline_metrics,
            "machines": self.machine_metrics,
            "workers": self.worker_metrics,
            "transporters": self.transporter_metrics,
            "buffers": self.buffer_metrics,
            "sources": self.source_metrics,
            "products": self.product_metrics,
            "parts": self.part_metrics,
            "from_to": self.from_to_matrix,
        }
        if self.event_log_enabled:
            frames["events"] = self.event_log
        return frames

    def export_csv(self, path: str | Path = "outputs/csv") -> dict[str, Path]:
        """Export standard result tables to a directory of CSV files."""
        target = Path(path)
        if target.suffix.casefold() == ".csv":
            target.parent.mkdir(parents=True, exist_ok=True)
            self.headline_metrics.to_csv(target, index=False)
            return {"headline": target}
        target.mkdir(parents=True, exist_ok=True)
        stem = _safe_name(self.scenario_name)
        outputs: dict[str, Path] = {}
        for name, frame in self.dataframes().items():
            output = target / f"{stem}_{name}.csv"
            frame.to_csv(output, index=False)
            outputs[name] = output
        return outputs

    def bottleneck_analysis(self) -> pd.DataFrame:
        """Return instructor-facing multi-signal bottleneck scores.

        This table is intentionally excluded from :meth:`report`.
        """
        frame = self.machine_metrics.copy()
        if frame.empty:
            return pd.DataFrame(
                columns=["machine", "utilization_signal", "queue_signal", "wait_signal", "score"]
            )
        signals = {
            "utilization_signal": frame["elapsed_utilization"],
            "queue_signal": frame["average_queue_length"],
            "wait_signal": frame["average_queue_waiting_time"],
        }
        result = frame[["machine"]].copy()
        for name, series in signals.items():
            maximum = float(series.max())
            result[name] = series / maximum if maximum > 0 else 0.0
        result["score"] = result[
            ["utilization_signal", "queue_signal", "wait_signal"]
        ].mean(axis=1)
        return result.sort_values("score", ascending=False, ignore_index=True)

    @property
    def likely_bottleneck(self) -> str | None:
        """Return the instructor-facing likely bottleneck Machine name."""
        analysis = self.bottleneck_analysis()
        return None if analysis.empty else str(analysis.iloc[0]["machine"])

    def export_instructor_results(self, path: str | Path) -> Path:
        """Save expected KPIs and bottleneck evidence as machine-readable JSON."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "scenario": self.scenario_name,
            "headline_metrics": self.headline_metrics.to_dict(orient="records"),
            "likely_bottleneck": self.likely_bottleneck,
            "bottleneck_analysis": self.bottleneck_analysis().to_dict(orient="records"),
        }
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return target

    def snapshot(self, at: float, **kwargs: Any) -> Any:
        """Draw a static reconstructed plant state at ``at`` seconds."""
        from .visualization import snapshot_result

        return snapshot_result(self, at=at, **kwargs)

    def animate(self, **kwargs: Any) -> Any:
        """Create a continuous Matplotlib animation and export GIF and MP4."""
        from .visualization import animate_result

        return animate_result(self, **kwargs)

    def plot_queue_lengths(self, **kwargs: Any) -> Any:
        """Plot automatic Machine queue lengths over time."""
        from .visualization import plot_queue_lengths

        return plot_queue_lengths(self, **kwargs)

    def plot_wip(self, **kwargs: Any) -> Any:
        """Plot time-weighted WIP changes over time."""
        from .visualization import plot_wip

        return plot_wip(self, **kwargs)

    def plot_cumulative_production(self, **kwargs: Any) -> Any:
        """Plot cumulative Sink arrivals over time."""
        from .visualization import plot_cumulative_production

        return plot_cumulative_production(self, **kwargs)

    def plot_utilization(self, **kwargs: Any) -> Any:
        """Plot resource utilization."""
        from .visualization import plot_utilization

        return plot_utilization(self, **kwargs)

    def plot_lead_times(self, **kwargs: Any) -> Any:
        """Draw the default Product lead-time box plot."""
        from .visualization import plot_lead_times

        return plot_lead_times(self, **kwargs)

    def plot_machine_states(self, **kwargs: Any) -> Any:
        """Plot Machine time by PROCESSING/BLOCKED/STARVED/WAITING/IDLE state."""
        from .visualization import plot_machine_states

        return plot_machine_states(self, **kwargs)

    def plot_travel(self, **kwargs: Any) -> Any:
        """Plot material travel by Product."""
        from .visualization import plot_travel

        return plot_travel(self, **kwargs)

    def spaghetti_diagram(self, product: str | None = None, **kwargs: Any) -> Any:
        """Draw material flows, optionally filtered to one Product."""
        from .visualization import spaghetti_diagram

        return spaghetti_diagram(self, product=product, **kwargs)

    def worker_spaghetti_diagram(self, worker: str | None = None, **kwargs: Any) -> Any:
        """Draw recorded Worker movement paths."""
        from .visualization import worker_spaghetti_diagram

        return worker_spaghetti_diagram(self, worker=worker, **kwargs)


class ReplicationResult:
    """Statistics across independent :class:`SimulationResult` runs."""

    METRICS = (
        "units_produced",
        "throughput_scheduled",
        "throughput_elapsed",
        "average_lead_time",
        "average_waiting_time",
        "average_processing_time",
        "average_transport_time",
        "total_material_travel_distance",
        "travel_distance_per_unit",
        "average_wip",
        "maximum_wip",
        "units_scrapped",
        "average_scrap_system_time",
    )

    def __init__(self, results: Sequence[SimulationResult]) -> None:
        self.results = list(results)

    @property
    def raw(self) -> pd.DataFrame:
        """Return one row of headline values per replication."""
        return pd.DataFrame(
            [
                {
                    "replication": index + 1,
                    "seed": result.seed,
                    **{metric: getattr(result, metric) for metric in self.METRICS},
                }
                for index, result in enumerate(self.results)
            ]
        )

    @property
    def summary(self) -> pd.DataFrame:
        """Return mean, sample standard deviation, and 95% confidence interval."""
        rows = []
        count = len(self.results)
        for metric in self.METRICS:
            values = self.raw[metric].astype(float)
            mean = float(values.mean())
            std = float(values.std(ddof=1)) if count > 1 else 0.0
            margin = 1.96 * std / math.sqrt(count) if count else 0.0
            rows.append(
                {
                    "metric": metric,
                    "mean": mean,
                    "standard_deviation": std,
                    "ci_95_low": mean - margin,
                    "ci_95_high": mean + margin,
                }
            )
        return pd.DataFrame(rows)

    def export_csv(self, path: str | Path = "outputs/csv/replications.csv") -> Path:
        """Export the replication summary to CSV."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.summary.to_csv(target, index=False)
        return target

    def plot(self, metric: str = "units_produced", **kwargs: Any) -> Any:
        """Plot a replication mean with its 95% confidence interval."""
        from .visualization import plot_replications

        return plot_replications(self, metric=metric, **kwargs)


class ScenarioComparison:
    """Structured baseline-relative KPI comparison across scenarios."""

    DEFAULT_METRICS = (
        "units_produced",
        "throughput_scheduled",
        "average_lead_time",
        "average_waiting_time",
        "total_material_travel_distance",
        "travel_distance_per_unit",
        "average_wip",
        "maximum_wip",
    )

    def __init__(
        self,
        results: Sequence[SimulationResult],
        metrics: Sequence[str] | None = None,
    ) -> None:
        if len(results) < 2:
            raise ValueError("compare requires a baseline and at least one scenario.")
        self.results = list(results)
        self.metrics = tuple(metrics or self.DEFAULT_METRICS)
        baseline = self.results[0]
        rows = []
        for result in self.results[1:]:
            for metric in self.metrics:
                base_value = float(getattr(baseline, metric))
                scenario_value = float(getattr(result, metric))
                difference = scenario_value - base_value
                rows.append(
                    {
                        "metric": metric,
                        "baseline": baseline.scenario_name,
                        "scenario": result.scenario_name,
                        "baseline_value": base_value,
                        "scenario_value": scenario_value,
                        "absolute_difference": difference,
                        "percentage_change": 100 * difference / base_value
                        if base_value
                        else np.nan,
                    }
                )
        self.dataframe = pd.DataFrame(rows)

    def plot(self, metric: str = "units_produced", **kwargs: Any) -> Any:
        """Plot values for one KPI across all compared scenarios."""
        from .visualization import plot_scenario_comparison

        return plot_scenario_comparison(self, metric=metric, **kwargs)

    def export_csv(self, path: str | Path = "outputs/csv/scenario_comparison.csv") -> Path:
        """Export the structured comparison table."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.dataframe.to_csv(target, index=False)
        return target


def compare(
    baseline: SimulationResult,
    *scenarios: SimulationResult,
    metrics: Sequence[str] | None = None,
) -> ScenarioComparison:
    """Compare scenarios to the first (baseline) result."""
    return ScenarioComparison([baseline, *scenarios], metrics=metrics)


def _mean(values: Iterable[float | None]) -> float:
    valid = [float(value) for value in values if value is not None]
    return float(np.mean(valid)) if valid else 0.0


def _safe_name(value: str) -> str:
    return "_".join(value.casefold().split()).replace("/", "-")


def _product_wip_area(parts: Sequence[Any]) -> float:
    """Return exact Part-seconds accumulated by one Product."""
    area = 0.0
    for part in parts:
        terminal = part.completion_time if part.completion_time is not None else part.scrapped_time
        if terminal is not None:
            area += terminal - part.created_time
    return float(area)


def _maximum_product_wip(parts: Sequence[Any]) -> int:
    """Return the largest simultaneous Part count for one Product."""
    events: list[tuple[float, int]] = []
    for part in parts:
        terminal = part.completion_time if part.completion_time is not None else part.scrapped_time
        if terminal is not None:
            events.extend(((float(part.created_time), 1), (float(terminal), -1)))
    current = maximum = 0
    for _, change in sorted(events, key=lambda item: (item[0], -item[1])):
        current += change
        maximum = max(maximum, current)
    return maximum
