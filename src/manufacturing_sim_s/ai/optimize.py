"""Small, explicit design spaces. Evaluate matched seeds and verify on fresh seeds."""
from __future__ import annotations

import itertools
import json
import math
import operator
from statistics import mean, stdev
from uuid import uuid4

from ..results import ReplicationResult, _t_critical_95
from . import addons
from .draft import PlantDraft
from .project import Project
from .providers import save_json
from .studies import latest

METRICS = (*ReplicationResult.METRICS, "total_cost", "profit", "cost_per_unit", "kwh")
OPS = {"<=": operator.le, ">=": operator.ge}
FIELDS = {"capacity", "processing_time", "speed", "batch_size", "arrivals", "tool_wear_rate"}


def plans(project, plan):
    if set(plan) != {"objective", "direction", "constraints", "factors", "replications", "budget"}:
        raise ValueError("Specify objective, direction, constraints, factors, replications and budget.")
    if plan["objective"] not in METRICS or plan["direction"] not in ("minimize", "maximize"):
        raise ValueError("Unknown metric or direction.")
    for metric, op, bound in plan["constraints"]:
        if metric not in METRICS or op not in OPS or not math.isfinite(bound):
            raise ValueError("Constraints require a metric, <= or >= and a finite bound.")
    n, budget = plan["replications"], plan["budget"]
    if type(n) is not int or type(budget) is not int or not 2 <= n <= 10 or not 1 <= budget <= 50:
        raise ValueError("Use 2–10 replications and a budget of 1–50 designs.")
    factors = plan["factors"]
    if not isinstance(factors, dict) or not 1 <= len(factors) <= 5:
        raise ValueError("Choose between one and five factors.")
    for field, choices in factors.items():
        if (not field.startswith("components.") or field.count(".") != 2 or field.split(".")[-1] not in FIELDS
                or not isinstance(choices, list) or not choices or len(choices) > 50
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in choices)):
            raise ValueError(f"Invalid search factor {field}. Use a list of numeric settings.")
    count = math.prod(map(len, factors.values()))
    if count > budget:
        raise ValueError(f"These factors require {count} designs. Reduce choices or increase budget.")
    return [dict(zip(factors, v)) for v in itertools.product(*factors.values())]


def candidate(project, changes, settings):
    draft = PlantDraft(project.draft.to_dict())
    for key, value in changes.items():
        draft.update(key, value)
    trial = Project(draft, project.name)
    trial.approve()
    plant = trial.checked_plant(settings["duration"], settings["seed"], settings["warm_up"], settings["replications"])
    return addons.attach(trial, plant)


def review(project, plan):
    settings = {**latest(project)["settings"], "replications": plan["replications"], "record_traces": False}
    options = plans(project, plan)
    for changes in options:
        candidate(project, changes, settings)
    return {"plan": plan, "settings": settings, "designs": len(options),
            "max_runs": (len(options) + 1) * settings["replications"],
            "revision": project.revision, "baseline": latest(project)["run"]}


def propose(project, ai, request):
    prompt = ('Return only JSON, e.g. {"objective":"average_lead_time","direction":"minimize",'
              '"constraints":[["units_produced",">=",5]],"factors":{"components.mill.capacity":[1,2]},'
              '"replications":3,"budget":2}. Choose explicit positive numeric settings. Maximum 50 designs '
              'and 2–10 replications. Use <= or >= constraints. If unsupported or unclear return '
              '{"advice":"a clarification question"}. No guesses about objectives. '
              f"Metrics {METRICS}. Allowed component fields {sorted(FIELDS)}. "
              + json.dumps(project.draft.to_dict()) + "\n" + request)
    return ai.generate(prompt, lambda plan: plan if "advice" in plan else review(project, plan))


def run(project, proposal):
    if project._approval != project.revision or review(project, proposal["plan"]) != proposal:
        raise ValueError("Review the current baseline, settings and budget before execution.")
    plan = proposal["plan"]
    n = plan["replications"]
    objective = plan["objective"]

    def evaluate(changes, offset):
        settings = dict(proposal["settings"])
        settings["seed"] += offset
        group = candidate(project, changes, settings).run_replications(**settings)
        values = {}
        for metric in {objective, *(row[0] for row in plan["constraints"])}:
            samples = [getattr(r, metric) if metric in ReplicationResult.METRICS else r.economics()[metric]
                       for r in group.results]
            if any(x is None or not math.isfinite(x) for x in samples):
                return {"changes": changes, "feasible": False, "reason": "Undefined " + metric}
            center = mean(samples)
            margin = _t_critical_95(n - 1) * stdev(samples) / math.sqrt(n)
            values[metric] = {"mean": center, "ci95": [center - margin, center + margin]}
        feasible = all(OPS[op](values[m]["mean"], bound) for m, op, bound in plan["constraints"])
        return {"changes": changes, "feasible": feasible, "score": values[objective]["mean"],
                "metrics": values, "first_seed": settings["seed"]}

    rows = [evaluate(changes, 0) for changes in plans(project, plan)]
    direction = 1 if plan["direction"] == "minimize" else -1
    rows.sort(key=lambda row: (not row["feasible"], direction * row.get("score", 0)))
    check = evaluate(rows[0]["changes"], n) if rows[0]["feasible"] else None
    result = {**proposal, "ranked": rows, "verification": check,
              "best": check["changes"] if check and check["feasible"] else None}
    save_json(project.root / "studies" / (uuid4().hex + ".json"), result)
    save_json(project.root / "study.json", result)
    return result
