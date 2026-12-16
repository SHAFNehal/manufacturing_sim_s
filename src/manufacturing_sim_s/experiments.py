"""Parallel parameter-sweep experiments and derivative-free simulation optimization."""

from __future__ import annotations

import itertools
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import pandas as pd

from .exceptions import PlantConfigurationError
from .plant import Plant
from .results import _t_critical_95


def apply_parameter_spec(plant: Plant, spec: str, value: Any) -> None:
    """Apply a parameter value using dotted target syntax.

    Supported formats:
    - ``"Plant.conwip_limit"`` -> sets attribute on ``plant``
    - ``"MachineName.capacity"`` or ``"Machine:MachineName.capacity"`` -> sets attribute on component
    """
    if "." not in spec:
        raise PlantConfigurationError(
            f"Parameter spec {spec!r} must use 'Target.attribute' syntax."
        )
    target_part, attr = spec.rsplit(".", 1)
    if target_part == "Plant":
        setattr(plant, attr, value)
        return
    if ":" in target_part:
        _, comp_name = target_part.split(":", 1)
    else:
        comp_name = target_part
    matches = [c for c in (*plant.components, *plant.pools) if c.name == comp_name]
    if len(matches) != 1:
        raise PlantConfigurationError(
            f"Component {comp_name!r} in parameter spec {spec!r} not uniquely found."
        )
    setattr(matches[0], attr, value)


@dataclass(frozen=True)
class IntParam:
    """Integer decision variable in ``[low, high]`` inclusive."""

    name: str
    low: int
    high: int
    apply: Callable[[Plant, int], None] | None = None

    def sample(self, rng: np.random.Generator) -> int:
        return int(rng.integers(self.low, self.high + 1))

    def mutate(self, value: int, rng: np.random.Generator) -> int:
        span = max(1, (self.high - self.low) // 3)
        delta = int(rng.integers(-span, span + 1))
        if delta == 0:
            delta = 1 if rng.random() < 0.5 else -1
        return int(min(self.high, max(self.low, value + delta)))


@dataclass(frozen=True)
class FloatParam:
    """Continuous decision variable in ``[low, high]``."""

    name: str
    low: float
    high: float
    apply: Callable[[Plant, float], None] | None = None

    def sample(self, rng: np.random.Generator) -> float:
        return float(rng.uniform(self.low, self.high))

    def mutate(self, value: float, rng: np.random.Generator) -> float:
        sigma = 0.15 * (self.high - self.low)
        candidate = float(value + rng.normal(0.0, sigma))
        return float(min(self.high, max(self.low, candidate)))


@dataclass(frozen=True)
class ChoiceParam:
    """Discrete categorical decision variable."""

    name: str
    choices: tuple[Any, ...]
    apply: Callable[[Plant, Any], None] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "choices", tuple(self.choices))
        if not self.choices:
            raise PlantConfigurationError(f"ChoiceParam {self.name} requires at least one choice.")

    def sample(self, rng: np.random.Generator) -> Any:
        return self.choices[int(rng.integers(0, len(self.choices)))]

    def mutate(self, value: Any, rng: np.random.Generator) -> Any:
        return self.sample(rng)


def _evaluate_scenario_worker(args: tuple[Any, ...]) -> dict[str, Any]:
    """Top-level picklable worker function for ProcessPoolExecutor."""
    (
        scenario_id,
        base_plant,
        params,
        appliers,
        replications,
        duration,
        warm_up,
        seed,
        metrics,
    ) = args
    scenario = base_plant.copy()
    for name, val in params.items():
        fn = appliers.get(name)
        if fn is not None:
            fn(scenario, val)
        else:
            apply_parameter_spec(scenario, name, val)

    rep_values: dict[str, list[float]] = {m: [] for m in metrics}
    for r in range(replications):
        rep_seed = None if seed is None else int(seed) + r
        res = scenario.run(
            duration=duration,
            seed=rep_seed,
            warm_up=warm_up,
            record_traces=False,
        )
        for m in metrics:
            rep_values[m].append(float(getattr(res, m)))

    row: dict[str, Any] = {"scenario_id": scenario_id, **params}
    t_crit = _t_critical_95(replications - 1) if replications > 1 else 0.0
    for m, vals in rep_values.items():
        arr = np.asarray(vals, dtype=float)
        mean = float(arr.mean())
        std = float(arr.std(ddof=1)) if replications > 1 else 0.0
        margin = t_crit * std / math.sqrt(replications) if replications > 1 else 0.0
        row[f"{m}_mean"] = mean
        row[f"{m}_std"] = std
        row[f"{m}_ci_low"] = mean - margin
        row[f"{m}_ci_high"] = mean + margin
    return row


class ExperimentResult:
    """Structured results from a multi-scenario :class:`Experiment` sweep."""

    def __init__(self, dataframe: pd.DataFrame, factors: list[str], metrics: tuple[str, ...]) -> None:
        self.dataframe = dataframe
        self.factors = factors
        self.metrics = metrics

    def best(self, metric: str, direction: str = "maximize") -> pd.Series:
        """Return the best scenario row for ``metric``."""
        col = f"{metric}_mean"
        if direction.casefold() == "maximize":
            idx = self.dataframe[col].idxmax()
        else:
            idx = self.dataframe[col].idxmin()
        return self.dataframe.loc[idx]

    def export_csv(self, path: str | Path = "outputs/csv/experiment.csv") -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.dataframe.to_csv(target, index=False)
        return target


class Experiment:
    """Parallel parameter-sweep runner supporting full factorial grid and Latin Hypercube Sampling."""

    DEFAULT_METRICS = (
        "units_produced",
        "throughput_scheduled",
        "average_lead_time",
        "average_wip",
        "total_material_travel_distance",
    )

    def __init__(
        self,
        base_plant: Plant,
        factors: Mapping[str, Sequence[Any]],
        *,
        replications: int = 3,
        duration: float = 3_600.0,
        warm_up: float = 0.0,
        seed: int | None = 42,
        sampling: str = "grid",
        n_samples: int | None = None,
        metrics: Sequence[str] | None = None,
        appliers: Mapping[str, Callable[[Plant, Any], None]] | None = None,
        max_workers: int | None = 1,
    ) -> None:
        if not factors:
            raise PlantConfigurationError("Experiment requires at least one factor.")
        self.base_plant = base_plant
        self.factors = {k: list(v) for k, v in factors.items()}
        self.replications = int(replications)
        self.duration = float(duration)
        self.warm_up = float(warm_up)
        self.seed = seed
        self.sampling = sampling.casefold()
        self.n_samples = n_samples
        self.metrics = tuple(metrics or self.DEFAULT_METRICS)
        self.appliers = dict(appliers or {})
        self.max_workers = max_workers

    def _design_points(self) -> list[dict[str, Any]]:
        names = list(self.factors.keys())
        if self.sampling == "grid":
            combos = itertools.product(*(self.factors[n] for n in names))
            return [dict(zip(names, combo)) for combo in combos]
        if self.sampling == "lhs":
            rng = np.random.default_rng(self.seed)
            n = self.n_samples or max(len(v) for v in self.factors.values())
            points: list[dict[str, Any]] = [{} for _ in range(n)]
            for name in names:
                levels = self.factors[name]
                perm = rng.permutation(n)
                for i, p in enumerate(perm):
                    idx = int((p / n) * len(levels))
                    points[i][name] = levels[min(idx, len(levels) - 1)]
            return points
        raise PlantConfigurationError("Experiment sampling must be 'grid' or 'lhs'.")

    def run(self) -> ExperimentResult:
        """Execute all scenarios and return an :class:`ExperimentResult`."""
        points = self._design_points()
        tasks = [
            (
                idx,
                self.base_plant,
                params,
                self.appliers,
                self.replications,
                self.duration,
                self.warm_up,
                self.seed,
                self.metrics,
            )
            for idx, params in enumerate(points)
        ]
        if self.max_workers == 1 or len(tasks) <= 1 or self.appliers:
            rows = [_evaluate_scenario_worker(t) for t in tasks]
        else:
            try:
                with ProcessPoolExecutor(max_workers=self.max_workers) as pool:
                    rows = list(pool.map(_evaluate_scenario_worker, tasks))
            except Exception:
                rows = [_evaluate_scenario_worker(t) for t in tasks]
        return ExperimentResult(pd.DataFrame(rows), list(self.factors.keys()), self.metrics)


@dataclass
class OptimizationResult:
    """Output of a simulation :class:`Optimizer` run."""

    best_params: dict[str, Any]
    best_score: float
    best_plant: Plant
    history: pd.DataFrame
    objective: str
    direction: str


class Optimizer:
    """Derivative-free simulation optimizer using evolutionary local search."""

    def __init__(
        self,
        base_plant: Plant,
        parameters: Sequence[IntParam | FloatParam | ChoiceParam],
        *,
        objective: str = "throughput_scheduled",
        direction: str = "maximize",
        constraints: Sequence[tuple[str, str, float]] | None = None,
        budget: int = 20,
        replications: int = 2,
        duration: float = 3_600.0,
        warm_up: float = 0.0,
        seed: int = 42,
    ) -> None:
        if not parameters:
            raise PlantConfigurationError("Optimizer requires at least one parameter.")
        self.base_plant = base_plant
        self.parameters = list(parameters)
        self.objective = objective
        self.direction = direction.casefold()
        if self.direction not in {"maximize", "minimize"}:
            raise PlantConfigurationError("Optimizer direction must be 'maximize' or 'minimize'.")
        self.constraints = list(constraints or [])
        self.budget = max(2, int(budget))
        self.replications = max(1, int(replications))
        self.duration = float(duration)
        self.warm_up = float(warm_up)
        self.seed = int(seed)

    def _build_plant(self, params: Mapping[str, Any]) -> Plant:
        candidate = self.base_plant.copy()
        for spec in self.parameters:
            val = params[spec.name]
            if spec.apply is not None:
                spec.apply(candidate, val)
            else:
                apply_parameter_spec(candidate, spec.name, val)
        return candidate

    def _check_constraints(self, means: Mapping[str, float]) -> bool:
        for metric, op, threshold in self.constraints:
            val = means[metric]
            if op == "<=" and not (val <= threshold):
                return False
            if op == "<" and not (val < threshold):
                return False
            if op == ">=" and not (val >= threshold):
                return False
            if op == ">" and not (val > threshold):
                return False
        return True

    def run(self) -> OptimizationResult:
        """Search parameter space within ``budget`` evaluations and return best feasible design."""
        rng = np.random.default_rng(self.seed)
        needed_metrics = list(
            dict.fromkeys([self.objective, *(c[0] for c in self.constraints)])
        )
        elite_pool: list[tuple[float, dict[str, Any]]] = []
        history_rows: list[dict[str, Any]] = []
        best_score = -float("inf") if self.direction == "maximize" else float("inf")
        best_params: dict[str, Any] = {}
        best_feasible = False

        initial_explore = max(2, self.budget // 3)
        for trial in range(self.budget):
            if trial < initial_explore or not elite_pool:
                params = {spec.name: spec.sample(rng) for spec in self.parameters}
            else:
                # Mutate one of the top elites
                parent = elite_pool[int(rng.integers(0, len(elite_pool)))][1]
                params = dict(parent)
                chosen = self.parameters[int(rng.integers(0, len(self.parameters)))]
                params[chosen.name] = chosen.mutate(params[chosen.name], rng)

            candidate = self._build_plant(params)
            totals = {m: 0.0 for m in needed_metrics}
            for r in range(self.replications):
                res = candidate.run(
                    duration=self.duration,
                    seed=self.seed + r,
                    warm_up=self.warm_up,
                    record_traces=False,
                )
                for m in needed_metrics:
                    totals[m] += float(getattr(res, m))
            means = {m: totals[m] / self.replications for m in needed_metrics}
            feasible = self._check_constraints(means)
            score = means[self.objective]

            is_better = False
            if feasible:
                if not best_feasible:
                    is_better = True
                elif self.direction == "maximize" and score > best_score:
                    is_better = True
                elif self.direction == "minimize" and score < best_score:
                    is_better = True
                elite_pool.append((score, params))
                elite_pool.sort(key=lambda item: item[0], reverse=(self.direction == "maximize"))
                elite_pool = elite_pool[: max(3, self.budget // 5)]
            elif not best_feasible and not best_params:
                is_better = True

            if is_better:
                best_score = score
                best_params = dict(params)
                best_feasible = feasible

            history_rows.append(
                {
                    "trial": trial + 1,
                    **params,
                    **means,
                    "feasible": feasible,
                    "best_so_far": best_score,
                }
            )

        return OptimizationResult(
            best_params=best_params,
            best_score=best_score,
            best_plant=self._build_plant(best_params),
            history=pd.DataFrame(history_rows),
            objective=self.objective,
            direction=self.direction,
        )
