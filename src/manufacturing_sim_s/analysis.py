"""Run economics, equipment effectiveness and classroom assessments."""
from __future__ import annotations

from dataclasses import dataclass, field
from html import escape
from math import isfinite

import pandas as pd

from .components import Source


@dataclass(frozen=True)
class Costs:
    """Illustrative USD rates. Hourly rates use elapsed observation hours."""
    price: float = 25
    material: float = 5
    purchase: float = 10000
    installation: float = 1000
    life_hours: float = 20000
    wage: float = 25
    handling: float = 8
    holding: float = 0.05
    scrap: float = 3
    rework: float = 2
    electricity: float = 0.12
    idle_kw: float = 0.4
    state_kw: dict[str, float] = field(default_factory=lambda: {
        "PROCESSING": 4, "SETUP": 2, "DOWN": 0.1, "OFF_SHIFT": 0})
    maintenance: float = 30
    lost_output: float = 0
    annual_hours: float = 2000

    def __post_init__(self):
        for value in [v for v in vars(self).values() if not isinstance(v, dict)] + list(self.state_kw.values()):
            if not isfinite(value) or value < 0:
                raise ValueError("Costs and power must be finite and nonnegative.")
        if not self.life_hours or not self.annual_hours:
            raise ValueError("Useful life and annual operating hours must be positive.")


def economics(run, costs=None):
    c = costs or Costs()
    hours = run.observation_elapsed / 3600
    capital = len(run._metrics.machines) * (c.purchase + c.installation)
    kwh = down = 0
    for row in run.machine_metrics.itertuples():
        down += row.down_time / 3600
        for state, seconds in (
            ("PROCESSING", row.processing_time), ("SETUP", row.setup_time),
            ("DOWN", row.down_time), ("OFF_SHIFT", row.off_shift_time),
            ("BLOCKED", row.blocked_time), ("STARVED", row.starved_time),
            ("WAITING_FOR_WORKER", row.waiting_for_worker_time), ("IDLE", row.idle_time)
        ):
            kwh += seconds * c.state_kw.get(state, c.idle_kw) / 3600
    materials = c.material * sum(x.units_released for x in run._metrics.sources.values())
    stored_hours = 0
    if run._metrics.production and run._metrics.production.accounts:
        accounts = run._metrics.production.bins
        issues = run.inventory
        supplies = issues[(issues.time >= run.warm_up) & (issues.action == "consumed")]
        materials += sum(accounts[r.sku, r.location].item.unit_cost * r.quantity for r in supplies.itertuples())
        issues = issues[(issues.time >= run.warm_up) & issues.action.isin(["issued", "shipped"])]
        for row in run.stock_balance.itertuples():
            item = accounts[row.sku, row.location].item
            stored_hours += row.observed_unit_hours
            if item.unit_cost:
                quantity = issues.loc[(issues.sku == row.sku) & (issues.location == row.location), "quantity"].sum()
                materials += item.unit_cost * quantity
                if any(p.name == row.sku and isinstance(p.route[0], Source) for p in run.plant.products):
                    materials -= c.material * quantity
        # Reverse only issues charged in this observation window. A staged
        # sibling returned to inventory can be issued again to a later order.
        for part in run._lifecycle():
            if part.created_time < run.warm_up or not part.attributes.get("_returned"):
                continue
            location = part.attributes.get("stock_location")
            if location:
                price = accounts[part.product.name, location].item.unit_cost
                materials -= price or (c.material if isinstance(part.product.route[0], Source) else 0)
    expenses = dict(
        materials=materials,
        labor=c.wage * len(run._metrics.workers) * hours,
        handling=c.handling * sum(t.travel_time for t in run._metrics.transporters.values()) / 3600,
        holding=c.holding * (run.average_wip * hours + stored_hours),
        scrap=c.scrap * run.units_scrapped,
        rework=c.rework * sum(sum(p.rework_counts.values()) for p in run.parts),
        energy=c.electricity * kwh, maintenance=c.maintenance * down,
        downtime=c.lost_output * down, depreciation=capital * hours / c.life_hours)
    total = sum(expenses.values())
    revenue = c.price * run.units_produced
    profit = revenue - total
    annual = profit * c.annual_hours / hours if hours else 0
    cash = annual + capital * c.annual_hours / c.life_hours
    return dict(**expenses, capital=capital, kwh=kwh, total_cost=total, revenue=revenue,
                profit=profit, cost_per_unit=total / run.units_produced if run.units_produced else None,
                annual_roi=annual / capital if capital else None,
                payback_years=capital / cash if capital and cash > 0 else None)


def effectiveness(run, ideal_cycles=None):
    """Slot-seconds aggregated by machine. Ideal cycles are seconds per batch or single cycle."""
    rows = []
    for m in run.machine_metrics.itertuples():
        stats = run._metrics.machines[m.machine]
        planned = m.capacity * run.observation_elapsed - m.off_shift_time
        available = max(0, planned - m.down_time - m.setup_time)
        ideal = (ideal_cycles or {}).get(m.machine)
        if ideal is not None and (not isfinite(ideal) or ideal <= 0):
            raise ValueError("Ideal cycle times must be positive and finite.")
        productive = m.processing_time if ideal is None else ideal * stats.cycles
        a = available / planned if planned else 0
        p = min(1, productive / available) if available else 0
        q = 1 - (stats.rejects + stats.escaped) / stats.processed if stats.processed else 0
        rows.append(dict(machine=m.machine, availability=a, performance=p, quality=q,
                         oee=a*p*q, cycles=stats.cycles, processed=stats.processed,
                         rejects=stats.rejects, escaped=stats.escaped, services=stats.services))
    return pd.DataFrame(rows)


def little_law(run):
    """Check the finite-window identity with clipped residence for every entity."""
    window = run.observation_elapsed
    residence = []
    for part in run.parts:
        end = next(t for t in (part.completion_time, part.scrapped_time,
                               part.attributes.get("_consumed_at"), run.elapsed_time) if t is not None)
        residence.append(max(0, end - max(run.warm_up, part.created_time)))
    rate = len(residence) / window if window else 0
    mean = sum(residence) / len(residence) if residence else 0
    error = abs(rate * mean - run.average_wip)
    return dict(wip=run.average_wip, entities_per_second=rate, mean_residence=mean,
                expected_wip=rate*mean, error=error, verified=error <= 1e-7 * max(1, run.average_wip))


def value_stream(run):
    rows = []
    for part in run.parts:
        step = 0
        for event in part.history:
            kind = event["event_type"]
            if kind not in ("processing_start", "wait_end", "transport_end"):
                continue
            step += 1
            rows.append(dict(product=part.product.name, part=part.part_id, step=step,
                             origin=event.get("from_location", ""), station=event.get("resource"),
                             activity=event.get("category", kind),
                             seconds=event["duration"], destination=event.get("to_location", "")))
    return pd.DataFrame(rows)


@dataclass(frozen=True)
class Target:
    metric: str
    operator: str
    threshold: float
    points: float = 1
    required: bool = False

    def __post_init__(self):
        if (self.operator not in ("<=", ">=", "==") or self.points < 0
                or not isfinite(self.points) or not isfinite(self.threshold)):
            raise ValueError("Use <=, >= or == with finite threshold and nonnegative points.")


def assess(run, targets, costs=None):
    from .results import ReplicationResult
    values = {k: getattr(run, k) for k in ReplicationResult.METRICS}
    values.update(economics(run, costs))
    values.update(machines=len(run._metrics.machines), workers=len(run._metrics.workers),
                  vehicles=len(run._metrics.transporters), unfinished=len(run.stalls),
                  scrap_rate=run.scrap_rate)
    rows = []
    for t in targets:
        if t.metric not in values:
            raise ValueError(f"Unknown grading metric: {t.metric}")
        v = values[t.metric]
        passed = v is not None and {"<=": v <= t.threshold, ">=": v >= t.threshold,
                                    "==": v == t.threshold}[t.operator]
        rows.append(dict(**vars(t), actual=v, passed=passed, earned=t.points if passed else 0))
    possible = sum(t.points for t in targets)
    allowed = all(r["passed"] or not r["required"] for r in rows)
    score = sum(r["earned"] for r in rows) if allowed else 0
    return dict(score=score, possible=possible, eligible=allowed, criteria=rows)


def _analysis_html(analysis):
    blocks = ["<h2>AI interpretation</h2>"]
    if "error" in analysis:
        return blocks[0] + f"<p>{escape(analysis['error'])}</p>"
    blocks.append(f"<p>{escape(analysis['scope'])}</p>")
    for section in analysis["sections"]:
        refs = " · ".join(escape(f"{ref['label']} = {ref['value']}") for ref in section["evidence"])
        blocks.append(f"<div style='break-inside:avoid;overflow-wrap:anywhere'>"
                      f"<h3>{escape(section['title'])}</h3><p>{escape(section['text'])}</p>"
                      f"<small>Simulation evidence · {refs}</small></div>")
    return "".join(blocks)


def export_report(run, path, *, costs=None, ideal_cycles=None, targets=(), analyst=None):
    """Write a printable, dependency-free report with evidence for each grade."""
    from .dashboard import write_page
    targets = list(targets)
    grade = assess(run, targets, costs)
    waste = dict(wait_seconds=sum(p.waiting_time for p in run.parts),
                 transport_feet=run.total_material_travel_distance, scrap=run.units_scrapped,
                 rework=sum(sum(p.rework_counts.values()) for p in run.parts),
                 inventory_unit_hours=run.average_wip*run.observation_elapsed/3600)
    blocks = [f"<p>Observation {run.warm_up:g}–{run.elapsed_time:g} s · Seed {run.seed}</p>"]
    if run.stalls:
        blocks.append("<p>Unfinished work · " + escape(", ".join(run.stalls)) + "</p>")
    if targets:
        blocks.append(f"<h2>Assessment · {grade['score']:g} / {grade['possible']:g}</h2>")
        if not grade["eligible"]:
            blocks.append("<p>A required constraint failed.</p>")
    analysis = getattr(run, "ai_analysis", None) if costs is None else None
    if analyst is not None:
        from .ai.analyst import interpret, metrics
        analysis = interpret(metrics(run, costs=costs), analyst)
    if analysis:
        blocks.append(_analysis_html(analysis))
    stream = value_stream(run)
    if not stream.empty:
        routes = []
        for product, group in stream.groupby("product"):
            sample = group[group.part == group.part.iloc[0]]
            steps = []
            for row in sample.itertuples():
                if row.activity == "transport_end":
                    if not steps:
                        steps.append(row.origin)
                    steps.append(f"{row.station} · {row.seconds:.1f} s travel")
                    steps.append(row.destination)
                elif row.activity == "processing_start":
                    if steps and steps[-1] == row.station:
                        steps.pop()
                    steps.append(f"{row.station} · {row.seconds:.1f} s processing")
                else:
                    steps.append(f"{row.activity.replace('_', ' ')} · {row.seconds:.1f} s wait")
            routes.append("<p><strong>" + escape(str(product)) + "</strong> · "
                          + " → ".join(map(escape, steps)) + "</p>")
        blocks.append("<h2>Value streams · first part of each product</h2>" + "<br>".join(routes))
        stream = stream.groupby(["product", "origin", "station", "activity", "destination"]).seconds.agg(
            ["count", "mean", "sum"]).reset_index()
    for name, frame in [
        ("Criteria", pd.DataFrame(grade["criteria"])), ("Production", run.headline_metrics),
        ("Plan and actuals", pd.DataFrame([run.planning_metrics]) if run.planning_metrics else pd.DataFrame()),
        ("Machine phases", run.machine_phases),
        ("Stock balance", run.stock_balance), ("Supplier performance", run.supplier_metrics),
        ("Kit dispositions", run.dispositions), ("Stock transfers", run.stock_transfers),
        ("Material balance", run.material_balance if run._metrics.production else pd.DataFrame()),
        ("Orders", run.order_metrics), ("Equipment effectiveness", effectiveness(run, ideal_cycles)),
        ("Bottleneck evidence", run.bottleneck_analysis()), ("Fleet", run.transporter_metrics),
        ("Economics · USD", pd.Series(economics(run, costs)).rename_axis("metric").reset_index(name="value")),
        ("Little’s Law · finite window", pd.DataFrame([little_law(run)])),
        ("Waste indicators", pd.DataFrame([waste])), ("Flow times · seconds", stream),
    ]:
        if not frame.empty:
            blocks.append(f"<h2>{name}</h2><div class='scroll'>" + frame.to_html(
                index=False, border=0, na_rep="—", float_format=lambda v: f"{v:,.4g}") + "</div>")
    for label, value in getattr(run, "custom_metrics", {}).items():
        blocks.append(f"<h2>{escape(label)}</h2><p>{value:,.5g}</p>")
    return write_page(path, run.scenario_name, "".join(blocks))
