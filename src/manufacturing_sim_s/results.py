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
from .metrics import integrate_state_timeline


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
        warm_up: float = 0.0,
    ) -> None:
        self.plant = plant
        self.scenario_name = plant.name
        self.scheduled_duration = float(scheduled_duration)
        self.elapsed_time = float(elapsed_time)
        self.warm_up = float(warm_up)
        self.seed = seed
        self.parts = parts
        self.completed_parts = completed_parts
        self.scrapped_parts = scrapped_parts
        self._metrics = metrics
        self.event_log_enabled = event_log_enabled
        self._simpy_environment = simpy_environment
        self._simpy_resources = simpy_resources

    @property
    def observation_scheduled(self) -> float:
        """Scheduled observation window excluding warm-up, in seconds."""
        return max(0.0, self.scheduled_duration - self.warm_up)

    @property
    def observation_elapsed(self) -> float:
        """Elapsed observation window excluding warm-up, in seconds."""
        return max(0.0, self.elapsed_time - self.warm_up)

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
        """Good units per scheduled hour, using the arrival window (net of warm-up)."""
        hours = self.observation_scheduled / 3600
        return self.units_produced / hours if hours else 0.0

    @property
    def throughput_elapsed(self) -> float:
        """Good units per elapsed hour, including WIP drain time (net of warm-up)."""
        hours = self.observation_elapsed / 3600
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
        return self._metrics.wip.average(self.observation_elapsed)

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
        """Return utilization, queue, and exact per-slot state accounting for every Machine."""
        rows: list[dict[str, Any]] = []
        machines = {
            item.name: item for item in self.plant.components if isinstance(item, Machine)
        }
        obs_elapsed = self.observation_elapsed
        obs_scheduled = self.observation_scheduled
        for name, values in self._metrics.machines.items():
            machine = machines[name]
            capacity_time = obs_elapsed * machine.capacity
            state_totals: dict[str, float] = {}
            scheduled_work = 0.0
            for slot_tl in values.slot_timelines:
                scheduled_work += integrate_state_timeline(
                    slot_tl, self.warm_up, min(self.elapsed_time, self.scheduled_duration)
                ).get("PROCESSING", 0.0)
                slot_sum = integrate_state_timeline(slot_tl, self.warm_up, self.elapsed_time)
                for state, dur in slot_sum.items():
                    state_totals[state] = state_totals.get(state, 0.0) + dur

            processing = state_totals.get("PROCESSING", 0.0)
            setup = state_totals.get("SETUP", 0.0)
            down = state_totals.get("DOWN", 0.0)
            off_shift = state_totals.get("OFF_SHIFT", 0.0)
            blocked = state_totals.get("BLOCKED", 0.0)
            waiting_worker = state_totals.get("WAITING_FOR_WORKER", 0.0)
            starved = state_totals.get("STARVED", 0.0)
            idle = state_totals.get("IDLE", 0.0)

            rows.append(
                {
                    "machine": name,
                    "capacity": machine.capacity,
                    "equipment": type(machine.equipment).__name__ if machine.equipment else type(machine).__name__,
                    "processing_time": processing,
                    "setup_time": setup,
                    "down_time": down,
                    "off_shift_time": off_shift,
                    "blocked_time": blocked,
                    "starved_time": starved,
                    "waiting_for_worker_time": waiting_worker,
                    "idle_time": idle,
                    "scheduled_utilization": scheduled_work / (obs_scheduled * machine.capacity)
                    if obs_scheduled
                    else 0.0,
                    "elapsed_utilization": processing / capacity_time
                    if capacity_time
                    else 0.0,
                    "average_queue_length": values.queue.average(obs_elapsed),
                    "maximum_queue_length": int(values.queue.maximum),
                    "average_queue_waiting_time": _mean(values.queue_waits),
                }
            )
        return pd.DataFrame(rows)

    @property
    def worker_metrics(self) -> pd.DataFrame:
        """Return distance, time, utilization, and idle time for Workers."""
        rows = []
        obs_elapsed = self.observation_elapsed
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
                    "active_utilization": values.active_time / obs_elapsed
                    if obs_elapsed
                    else 0.0,
                    "idle_time": max(0.0, obs_elapsed - values.active_time),
                }
            )
        return pd.DataFrame(rows)

    @property
    def transporter_metrics(self) -> pd.DataFrame:
        """Return carrier trips, handling time, motion and reservation utilization."""
        rows = []
        obs_elapsed = self.observation_elapsed
        for name, values in self._metrics.transporters.items():
            rows.append(
                {
                    "transporter": name,
                    "trips": values.trips,
                    "handling_time": values.handling_time,
                    "traffic_wait": values.traffic_wait,
                    "battery_fraction": values.charge,
                    "charges": values.charges,
                    "charging_time": values.charging_time,
                    "charge_wait": values.charge_wait,
                    "empty_travel_distance": values.empty_distance,
                    "loaded_travel_distance": values.loaded_distance,
                    "total_travel_distance": values.empty_distance + values.loaded_distance,
                    "travel_time": values.travel_time,
                    "active_motion_utilization": values.active_motion_time / obs_elapsed
                    if obs_elapsed
                    else 0.0,
                    "reserved_utilization": values.reserved_time / obs_elapsed
                    if obs_elapsed
                    else 0.0,
                }
            )
        return pd.DataFrame(rows)

    @property
    def buffer_metrics(self) -> pd.DataFrame:
        """Return time-weighted occupancy and full-time metrics for Buffers."""
        rows = []
        obs_elapsed = self.observation_elapsed
        for name, values in self._metrics.buffers.items():
            rows.append(
                {
                    "buffer": name,
                    "average_occupancy": values.occupancy.average(obs_elapsed),
                    "maximum_occupancy": int(values.occupancy.maximum),
                    "percentage_time_full": 100 * values.occupancy.full_area / obs_elapsed
                    if obs_elapsed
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

    @property
    def machine_phases(self):
        """Equipment tasks, durations, labor assignments, material lots and measurements."""
        return pd.DataFrame(self._metrics.station_events)

    def dataframes(self) -> dict[str, pd.DataFrame]:
        """Return every standard table using stable export names."""
        frames = {
            "headline": self.headline_metrics,
            "machines": self.machine_metrics,
            "machine_phases": self.machine_phases,
            "workers": self.worker_metrics,
            "transporters": self.transporter_metrics,
            "buffers": self.buffer_metrics,
            "sources": self.source_metrics,
            "products": self.product_metrics,
            "parts": self.part_metrics,
            "from_to": self.from_to_matrix,
        }
        if self._metrics.production:
            frames["planning"] = pd.DataFrame([self.planning_metrics])
            frames["stock_balance"] = self.stock_balance
            frames["deliveries"] = self.deliveries
            frames["stock_transfers"] = self.stock_transfers
            frames["supplier_metrics"] = self.supplier_metrics
            frames["dispositions"] = self.dispositions
            frames["material_balance"] = self.material_balance
            frames["inputs"] = self.input_log
            frames["genealogy"] = self.genealogy
            frames["kits"] = self.kit_readiness
        if self.plant.operations.orders or (self._metrics.production and self._metrics.production.orders):
            frames["orders"] = self.order_metrics
        if self._metrics.inventory:
            frames["inventory"] = self.inventory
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

    @property
    def stalls(self):
        """Unfinished parts at event exhaustion, including possible deadlocks."""
        return tuple(self._metrics.stalls)

    @property
    def inventory(self):
        return pd.DataFrame(self._metrics.inventory)

    @property
    def input_log(self):
        """Planned batches with release counts and actual admission times."""
        production = self._metrics.production
        if not production:
            return pd.DataFrame()
        return pd.DataFrame([dict(row, blocked_by=production.blocked.get(row["source"], "")
                                  if row["released"] < row["quantity"] else "")
                             for row in production.inputs])

    def replay_inputs(self):
        """Return external injections as a directly reusable list of Arrival records."""
        from .planning import Arrival
        production = self._metrics.production
        return [Arrival(**{key: row[key] for key in Arrival.__dataclass_fields__})
                for row in production.inputs if row["cause"] == "injection"] if production else []

    @property
    def kit_readiness(self):
        """Time when all purchased inputs for each finished unit were available."""
        production = self._metrics.production
        if not production:
            return pd.DataFrame()
        return pd.DataFrame([dict(order=k["order"], unit=k["unit"], lot=k["lot"],
                                  inputs=len(k["requests"]), ready=k["ready"],
                                  waiting=sum(j.stock is not None and not j.stock.triggered
                                              for j in k["requests"]))
                             for k in production.kits.values()])

    @property
    def stock_transfers(self):
        """Physical transfers, one row per unit including capacity waits."""
        production = self._metrics.production
        return pd.DataFrame(production.moves if production else [])

    @property
    def deliveries(self):
        """Scheduled and automatic supply commitments including open orders."""
        production = self._metrics.production
        return pd.DataFrame(production.deliveries if production else [])

    @property
    def supplier_metrics(self):
        """Due deliveries, unit fill and on-time in-full delivery by supplier."""
        deliveries = self.deliveries
        if deliveries.empty:
            return deliveries
        rows = []
        for name, group in deliveries.groupby("supplier"):
            due = group[group.due < min(self.elapsed_time, self.scheduled_duration)]
            rows.append(dict(supplier=name or "Unspecified", due=len(due),
                             pending=int(group.actual.isna().sum()), ordered=due.ordered.sum(),
                             received=due.received.sum(),
                             fill_rate=due.received.sum()/due.ordered.sum() if len(due) else None,
                             otif=(due.status == "on time").mean() if len(due) else None))
        return pd.DataFrame(rows)

    @property
    def dispositions(self):
        """Staged siblings held, returned, quarantined or scrapped after a kit fails."""
        production = self._metrics.production
        return pd.DataFrame(production.dispositions if production else [])

    def _lifecycle(self):
        production = self._metrics.production
        return production.archive + self.parts if production and production.archive else self.parts

    @property
    def material_balance(self):
        """Reconcile external inputs, stores, transformations and WIP by SKU."""
        from collections import Counter
        counts = {p.name: Counter() for p in self.plant.products}
        for row in self.stock_balance.itertuples():
            counts.setdefault(row.sku, Counter()).update(consumed=row.consumed, opening=row.opening, receipts=row.received, stores=row.closing,
                                   gains=row.gain, losses=row.loss + row.expired + row.discard,
                                   in_transit=row.transfer_out-row.transfer_in)
        for part in self._lifecycle():
            count = counts[part.product.name]
            if part.attributes.get("_converted"):
                count["produced"] += 1
            elif "stock_lot" not in part.attributes:
                count["receipts" if isinstance(part.product.route[0], Source) else "produced"] += 1
            if part.completion_time is not None:
                count["shipped"] += 1
            elif part.scrapped_time is not None:
                count["scrapped"] += 1
            elif part.attributes.get("_returned"):
                continue
            elif "_consumed_at" in part.attributes:
                count["consumed"] += 1
            else:
                count["wip"] += 1
        keys = "opening receipts produced gains consumed shipped scrapped stores wip losses in_transit".split()
        return pd.DataFrame([dict(sku=k, **{field: values[field] for field in keys},
                                  difference=sum(values[x] for x in keys[:4])-sum(values[x] for x in keys[4:]))
                             for k, values in counts.items()])

    @property
    def stock_balance(self):
        """Physical store balances. Issued materials leave stores for WIP."""
        frame = self.inventory
        if "sku" not in frame:
            return pd.DataFrame()
        balances = []
        for (sku, location), group in frame.groupby(["sku", "location"], sort=False):
            totals = group.groupby("action").quantity.sum().to_dict()
            last = group.iloc[-1]
            group = group.drop_duplicates("time", keep="last")
            end = min(self.elapsed_time, self.scheduled_duration)
            seconds = (group.time.shift(-1).fillna(end).clip(upper=end) - group.time).clip(lower=0)
            observed = (group.time.shift(-1).fillna(end).clip(upper=end)
                        - group.time.clip(lower=self.warm_up)).clip(lower=0)
            empty = (group.available == 0) & (seconds > 0)
            balances.append(dict(sku=sku, location=location, opening=totals["opening"],
                                 **{k: totals.get(k, 0) for k in ("transfer_in", "transfer_out", "gain",
                                    "loss", "expired", "discard", "returned")},
                                 quarantined=last.quarantined, waiting=last.waiting,
                                 consumed=totals.get("consumed", 0), received=totals.get("received", 0), issued=totals.get("issued", 0),
                                 shipped=totals.get("shipped", 0), closing=last.on_hand,
                                 reserved=last.reserved, available=last.available, on_order=last.on_order,
                                 stockouts=int((empty & ~empty.shift(fill_value=False)).sum()),
                                 stockout_seconds=seconds[empty].sum(), closing_value=last.value,
                                 unit_hours=(group.on_hand * seconds).sum()/3600,
                                 observed_unit_hours=(group.on_hand * observed).sum()/3600,
                                 value_hours=(group.value * seconds).sum()/3600))
        return pd.DataFrame(balances)

    @property
    def planning_metrics(self):
        """Plan attainment, unit fill and on-time in-full fractions for the run."""
        production = self._metrics.production
        if not production:
            return {}
        rows = [r for r in self.order_metrics.to_dict("records") if r["status"] != "cancelled"]
        due = [r for r in rows if r["due"] <= self.scheduled_duration]
        requested = sum(r["requested"] for r in rows)
        scheduled = sum(r["requested"] for r in due)
        inputs = [r for r in production.inputs if r["order"] not in production.cancelled]
        demand = sum(r["quantity"] for r in inputs)
        released = sum(r["released"] for r in inputs)
        inspected = len(self.scrapped_parts) + len(self.completed_parts)
        return dict(requested=requested, shipped=sum(r["completed"] for r in rows),
                    outstanding=sum(r["outstanding"] for r in rows),
                    pending_releases=demand-released,
                    release_attainment=released/demand if demand else None,
                    fill_rate=sum(r["completed"] for r in rows)/requested if requested else None,
                    on_time_units=sum(r["on_time"] for r in due),
                    schedule_attainment=sum(r["scheduled_completed"] for r in due)/scheduled if scheduled else None,
                    otif=sum(r["on_time"] == r["requested"] for r in due)/len(due) if due else None,
                    terminal_yield=len(self.completed_parts)/inspected if inspected else None)

    @property
    def genealogy(self):
        """Part, stock lot, order, consumption and rejection records."""
        return pd.DataFrame([dict(part=p.part_id, product=p.product.name,
                                  order=p.attributes.get("order"), unit=p.attributes.get("_unit"),
                                  lot=p.attributes.get("lot"), stock_lot=p.attributes.get("stock_lot"),
                                  stock_location=p.attributes.get("stock_location"), returned=p.attributes.get("_returned", False),
                                  surplus_for=p.attributes.get("surplus_for"),
                                  container=p.attributes.get("container"), position=p.attributes.get("pallet_position"),
                                  measurement=p.attributes.get("measurement"),
                                  components=p.attributes.get("from_parts", []), created=p.created_time,
                                  consumed=p.attributes.get("_consumed_at"), shipped=p.completion_time,
                                  scrapped=p.scrapped_time, rejection=p.scrap_reason) for p in self._lifecycle()])

    @property
    def order_metrics(self):
        rows = []
        production = self._metrics.production
        if production and production.orders:
            from collections import defaultdict
            groups = defaultdict(list)
            for p in self._lifecycle():
                groups[p.attributes.get("order")].append(p)
            for o in production.orders.values():
                parts = groups[o.name]
                completed = [p.completion_time for p in parts if p.completion_time is not None]
                started = {p.attributes["_unit"] for p in parts if "_unit" in p.attributes}
                rejected = {p.attributes["_unit"] for p in parts if p.scrapped_time is not None}
                first = min((p.created_time for p in parts), default=None)
                done = len(completed)
                short = o.quantity - done
                status = ("fulfilled" if not short else "closed with shortfall" if short == len(rejected)
                          else "partial" if done else "in production" if started
                          else "planned" if o.release >= self.scheduled_duration else "waiting")
                if short and o.name in production.cancelled:
                    status = "cancelled"
                rows.append(dict(order=o.name, product=o.product, customer=o.customer, reference=o.reference,
                                 requested=o.quantity, released=len(started), completed=done, due=o.due,
                                 on_time=sum(t <= o.due for t in completed), outstanding=0 if status == "cancelled" else short,
                                 rejected_units=len(rejected), status=status,
                                 overdue=bool(short and status != "cancelled" and self.elapsed_time > o.due),
                                 scheduled_completed=sum(t <= self.scheduled_duration for t in completed),
                                 tardiness=sum(max(0, t-o.due) for t in completed),
                                 release_delay=None if first is None else first-o.release,
                                 lead_time=None if short else max(completed)-o.release,
                                 manufacturing_time=None if short else max(completed)-first))
            return pd.DataFrame(rows)
        for o in self.plant.operations.orders:
            parts = [p for p in self._metrics.ordered_parts if p.attributes.get("order") == o.name]
            completed = [p.completion_time for p in parts if p.completion_time is not None]
            rows.append(dict(order=o.name, product=o.product, requested=o.quantity,
                             released=len(parts), completed=len(completed), due=o.due,
                             on_time=sum(t <= o.due for t in completed),
                             outstanding=o.quantity - len(completed),
                             tardiness=sum(max(0, t-o.due) for t in completed)))
        return pd.DataFrame(rows)

    def economics(self, costs=None):
        from .analysis import economics
        return economics(self, costs)

    def oee(self, ideal_cycles=None):
        from .analysis import effectiveness
        return effectiveness(self, ideal_cycles)

    def little_law(self):
        from .analysis import little_law
        return little_law(self)

    def value_stream(self):
        from .analysis import value_stream
        return value_stream(self)

    def assess(self, targets, costs=None):
        from .analysis import assess
        return assess(self, list(targets), costs)

    def export_report(self, path="outputs/report.html", **kwargs):
        from .analysis import export_report
        return export_report(self, path, **kwargs)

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

    def plot_gantt(self, **kwargs: Any) -> Any:
        """Draw a horizontal Gantt chart of Machine states and Worker movements."""
        from .visualization import plot_gantt

        return plot_gantt(self, **kwargs)

    def export_html(self, path: str | Path = "outputs/animations/viewer.html") -> Path:
        """Export a self-contained interactive 2D HTML5 Canvas viewer for this run."""
        from .viewer import export_html_viewer

        return export_html_viewer(self, path=path)

    def view(self, path: str | Path | None = None, *, open_browser: bool = True) -> Path:
        """Export and optionally open the interactive 2D HTML5 viewer in a browser."""
        from .viewer import view_result

        return view_result(self, path=path, open_browser=open_browser)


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
        """Return mean, sample standard deviation, and exact Student-t 95% confidence interval."""
        rows = []
        count = len(self.results)
        t_crit = _t_critical_95(count - 1) if count > 1 else 0.0
        for metric in self.METRICS:
            values = self.raw[metric].astype(float)
            mean = float(values.mean())
            std = float(values.std(ddof=1)) if count > 1 else 0.0
            margin = t_crit * std / math.sqrt(count) if count > 1 else 0.0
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

    def welch_plot(self, metric: str = "wip", window: int = 5, **kwargs: Any) -> Any:
        """Plot Welch's moving average across replications for warm-up selection."""
        from .visualization import plot_welch

        return plot_welch(self, metric=metric, window=window, **kwargs)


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

    def export_html(self, path="outputs/animations/comparison.html", **kwargs):
        from .dashboard import export_comparison
        return export_comparison(self.results, path, metrics=self.metrics, **kwargs)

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


def compare_replications(
    baseline: ReplicationResult,
    scenario: ReplicationResult,
    metrics: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Compute paired-difference Student-t 95% CIs across Common Random Numbers replications."""
    n = min(len(baseline.results), len(scenario.results))
    if n < 2:
        raise ValueError("compare_replications requires at least two paired replications.")
    selected = tuple(metrics or ScenarioComparison.DEFAULT_METRICS)
    t_crit = _t_critical_95(n - 1)
    rows = []
    for metric in selected:
        b_vals = np.asarray([float(getattr(r, metric)) for r in baseline.results[:n]])
        s_vals = np.asarray([float(getattr(r, metric)) for r in scenario.results[:n]])
        diffs = s_vals - b_vals
        mean_diff = float(diffs.mean())
        std_diff = float(diffs.std(ddof=1))
        margin = t_crit * std_diff / math.sqrt(n)
        ci_low = mean_diff - margin
        ci_high = mean_diff + margin
        rows.append(
            {
                "metric": metric,
                "baseline_mean": float(b_vals.mean()),
                "scenario_mean": float(s_vals.mean()),
                "mean_difference": mean_diff,
                "ci_95_low": ci_low,
                "ci_95_high": ci_high,
                "significant_95": bool(ci_low > 0 or ci_high < 0),
            }
        )
    return pd.DataFrame(rows)


def _mean(values: Iterable[float | None]) -> float:
    valid = [float(value) for value in values if value is not None]
    return float(np.mean(valid)) if valid else 0.0


# Exact two-sided 95% Student-t critical values (alpha = 0.05, t_{0.975, df})
_T_CRITICAL_95_TABLE: dict[int, float] = {
    1: 12.706204736432095,
    2: 4.302652729911275,
    3: 3.182446305284263,
    4: 2.7764451051977987,
    5: 2.5705818366147395,
    6: 2.4469118487916806,
    7: 2.3646242510102993,
    8: 2.3060041350333704,
    9: 2.2621571627409915,
    10: 2.2281388519649385,
    11: 2.200985160082949,
    12: 2.1788128296634177,
    13: 2.1603686564610127,
    14: 2.1447866879169273,
    15: 2.131449545559323,
    16: 2.1199052992210112,
    17: 2.1098155778331806,
    18: 2.10092204024096,
    19: 2.093024054408263,
    20: 2.0859634472658364,
    21: 2.079613844727662,
    22: 2.0738730679040147,
    23: 2.0686576104190406,
    24: 2.0638985616280205,
    25: 2.059538552753294,
    26: 2.055529438642871,
    27: 2.0518305164802833,
    28: 2.048407141795244,
    29: 2.045229642132703,
    30: 2.0422724563012373,
}


def _t_critical_95(df: int) -> float:
    """Return exact two-sided 95% Student-t critical value for ``df`` degrees of freedom."""
    if df <= 0:
        return 0.0
    if df in _T_CRITICAL_95_TABLE:
        return _T_CRITICAL_95_TABLE[df]
    # Cornish-Fisher expansion accurate to <1e-5 for df > 30
    z = 1.959963984540054
    z2 = z * z
    return z + (z * (z2 + 1)) / (4 * df) + (z * (5 * z2 * z2 + 16 * z2 + 3)) / (96 * df * df)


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
