"""ML / AI / RL research layer: Gymnasium-compatible PlantEnv, observations, rewards, and dataset export."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np
import pandas as pd

from .components import AGV, Buffer, Forklift, Machine, Worker
from .engine import SimulationEngine
from .exceptions import PlantConfigurationError
from .plant import Plant
from .routing import DynamicRoute

_MACHINE_STATES = (
    "PROCESSING",
    "SETUP",
    "DOWN",
    "OFF_SHIFT",
    "BLOCKED",
    "WAITING_FOR_WORKER",
    "STARVED",
    "IDLE",
)


class ObservationBuilder:
    """Build normalized NumPy vector or GNN-ready graph observations from a live engine."""

    def __init__(
        self,
        plant: Plant,
        *,
        mode: str = "vector",
        wip_scale: float = 20.0,
        queue_scale: float = 10.0,
    ) -> None:
        self.plant = plant
        self.mode = mode.casefold()
        if self.mode not in {"vector", "graph"}:
            raise PlantConfigurationError("ObservationBuilder mode must be 'vector' or 'graph'.")
        self.wip_scale = float(max(1.0, wip_scale))
        self.queue_scale = float(max(1.0, queue_scale))
        self.machines = [c for c in plant.components if isinstance(c, Machine)]
        self.buffers = [c for c in plant.components if isinstance(c, Buffer)]
        self.mobiles = [c for c in plant.components if isinstance(c, (Worker, AGV, Forklift))]
        self.stationary = [c for c in plant.components if c.is_stationary]
        self._node_idx = {c.name: i for i, c in enumerate(self.stationary)}

    @property
    def vector_dim(self) -> int:
        """Length of flat vector observation."""
        return (
            2
            + len(self.machines) * (1 + len(_MACHINE_STATES))
            + len(self.buffers)
            + len(self.mobiles) * 3
        )

    def build(self, engine: SimulationEngine) -> np.ndarray | dict[str, np.ndarray]:
        """Extract current observation from ``engine``."""
        if self.mode == "graph":
            return self._build_graph(engine)
        return self._build_vector(engine)

    def _build_vector(self, engine: SimulationEngine) -> np.ndarray:
        feats: list[float] = [
            min(2.0, float(engine.env.now) / max(1.0, engine.duration)),
            float(engine.metrics.wip.value) / self.wip_scale,
        ]
        for m in self.machines:
            mm = engine.metrics.machines[m.name]
            feats.append(float(mm.queue.value) / self.queue_scale)
            state = mm.state_timeline[-1][1]
            for s in _MACHINE_STATES:
                feats.append(1.0 if state == s else 0.0)
        for b in self.buffers:
            bm = engine.metrics.buffers[b.name]
            cap = float(b.capacity) if b.capacity is not None else self.queue_scale
            feats.append(float(bm.occupancy.value) / max(1.0, cap))
        for mob in self.mobiles:
            px, py = engine.positions[mob]
            res = (
                engine.worker_resources[mob]
                if isinstance(mob, Worker)
                else engine.transporter_resources[mob]
            )
            feats.extend(
                [
                    px / max(1.0, self.plant.width),
                    py / max(1.0, self.plant.height),
                    1.0 if res.count >= res.capacity else 0.0,
                ]
            )
        return np.asarray(feats, dtype=np.float32)

    def _build_graph(self, engine: SimulationEngine) -> dict[str, np.ndarray]:
        node_rows = []
        for comp in self.stationary:
            cx, cy = comp.center
            q_val = 0.0
            busy = 0.0
            if isinstance(comp, Machine):
                mm = engine.metrics.machines[comp.name]
                q_val = float(mm.queue.value) / self.queue_scale
                busy = 1.0 if mm.state_timeline[-1][1] == "PROCESSING" else 0.0
            elif isinstance(comp, Buffer):
                bm = engine.metrics.buffers[comp.name]
                cap = float(comp.capacity) if comp.capacity is not None else self.queue_scale
                q_val = float(bm.occupancy.value) / max(1.0, cap)
            node_rows.append(
                [
                    cx / max(1.0, self.plant.width),
                    cy / max(1.0, self.plant.height),
                    q_val,
                    busy,
                ]
            )
        src_idx, dst_idx, edge_feats = [], [], []
        diag = max(1.0, float(np.hypot(self.plant.width, self.plant.height)))
        for prod in self.plant.products:
            for o, d in self.plant._possible_edges(prod):
                if o.name in self._node_idx and d.name in self._node_idx:
                    src_idx.append(self._node_idx[o.name])
                    dst_idx.append(self._node_idx[d.name])
                    edge_feats.append([self.plant.distance(o, d) / diag])
        edge_index = (
            np.asarray([src_idx, dst_idx], dtype=np.int64)
            if src_idx
            else np.zeros((2, 0), dtype=np.int64)
        )
        edge_attr = (
            np.asarray(edge_feats, dtype=np.float32)
            if edge_feats
            else np.zeros((0, 1), dtype=np.float32)
        )
        global_feats = np.asarray(
            [
                float(engine.env.now) / max(1.0, engine.duration),
                float(engine.metrics.wip.value) / self.wip_scale,
                float(len(engine.completed)),
                float(len(engine.scrapped)),
            ],
            dtype=np.float32,
        )
        return {
            "node_features": np.asarray(node_rows, dtype=np.float32),
            "edge_index": edge_index,
            "edge_features": edge_attr,
            "global_features": global_feats,
        }


@dataclass
class RewardFunction:
    """Composable incremental reward function for RL training."""

    throughput_weight: float = 10.0
    wip_weight: float = 0.01
    scrap_weight: float = 5.0
    custom_fn: Callable[[dict[str, Any], dict[str, Any], float], float] | None = None

    def compute(self, prev: dict[str, Any], curr: dict[str, Any], dt: float) -> float:
        if self.custom_fn is not None:
            return float(self.custom_fn(prev, curr, dt))
        d_prod = float(curr["units_produced"] - prev["units_produced"])
        d_scrap = float(curr["units_scrapped"] - prev["units_scrapped"])
        avg_wip = 0.5 * (float(prev["wip"]) + float(curr["wip"]))
        return (
            self.throughput_weight * d_prod
            - self.wip_weight * avg_wip * max(0.0, dt)
            - self.scrap_weight * d_scrap
        )


class PlantEnv:
    """Gymnasium-compatible RL environment wrapping :class:`Plant` and :class:`SimulationEngine`.

    Supports:
    - ``mode="event"``: advances to each external :class:`DynamicRoute` decision epoch.
    - ``mode="interval"``: advances by fixed ``dt`` seconds per step (applying an optional
      ``action_handler(engine, action)``).
    - Action masking via ``info["action_mask"]``.
    - Offline trajectory recording & export (``.npz`` / ``.csv``) and interactive HTML5
      policy rollout rendering via :meth:`render_html`.
    """

    def __init__(
        self,
        plant: Plant,
        *,
        duration: float = 3_600.0,
        mode: str = "event",
        dt: float = 60.0,
        obs_mode: str = "vector",
        reward_fn: RewardFunction | None = None,
        action_handler: Callable[[SimulationEngine, Any], None] | None = None,
        num_actions: int | None = None,
        record_traces: bool = False,
        record_transitions: bool = True,
    ) -> None:
        self.base_plant = plant
        self.duration = float(duration)
        self.mode = mode.casefold()
        if self.mode not in {"event", "interval"}:
            raise PlantConfigurationError("PlantEnv mode must be 'event' or 'interval'.")
        self.dt = float(dt)
        self.obs_mode = obs_mode
        self.reward_fn = reward_fn or RewardFunction()
        self.action_handler = action_handler
        self.record_traces = bool(record_traces)
        self.record_transitions = bool(record_transitions)

        # Infer discrete action space size from DynamicRoute candidates if not explicitly provided
        if num_actions is None:
            max_cand = 1
            for prod in plant.products:
                for item in prod.route:
                    if isinstance(item, DynamicRoute):
                        max_cand = max(max_cand, len(item.candidates))
            num_actions = max_cand
        self.num_actions = int(max(1, num_actions))

        self.plant: Plant = plant.copy()
        self.obs_builder = ObservationBuilder(self.plant, mode=self.obs_mode)
        self.engine: SimulationEngine | None = None
        self._last_snapshot: dict[str, Any] = {}
        self._last_obs: Any = None
        self.transitions: list[dict[str, Any]] = []

    def action_mask(self) -> np.ndarray:
        """Return boolean mask of shape ``(num_actions,)`` marking valid discrete actions."""
        mask = np.zeros(self.num_actions, dtype=bool)
        if self.engine is not None and self.engine.pending_decision is not None:
            n_valid = min(self.num_actions, len(self.engine.pending_decision["candidates"]))
            mask[:n_valid] = True
        else:
            mask[:] = True
        return mask

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[Any, dict[str, Any]]:
        """Reset the plant and advance to the first decision epoch (or ``t = 0``)."""
        self.plant = self.base_plant.copy()
        self.plant.validate()
        self.obs_builder = ObservationBuilder(self.plant, mode=self.obs_mode)
        self.engine = SimulationEngine(
            self.plant,
            duration=self.duration,
            seed=seed,
            record_traces=self.record_traces,
            external_rl_control=(self.mode == "event"),
        )
        self.engine.start()
        self.transitions = []
        if self.mode == "event":
            self.engine.step_to_decision()
        self._last_snapshot = self.engine.state_snapshot()
        obs = self.obs_builder.build(self.engine)
        self._last_obs = obs
        info = {
            "time": float(self.engine.env.now),
            "action_mask": self.action_mask(),
            "pending_decision": self.engine.pending_decision["type"]
            if self.engine.pending_decision
            else None,
        }
        return obs, info

    def step(self, action: Any) -> tuple[Any, float, bool, bool, dict[str, Any]]:
        """Apply ``action``, advance simulation, and return ``(obs, reward, terminated, truncated, info)``."""
        if self.engine is None:
            raise PlantConfigurationError("Call env.reset() before env.step().")

        prev_snap = self._last_snapshot
        prev_obs = self._last_obs
        prev_mask = self.action_mask()

        if self.mode == "event":
            if self.engine.pending_decision is not None:
                self.engine.apply_decision(action)
            self.engine.step_to_decision()
            terminated = self.engine.is_finished
        else:
            if self.action_handler is not None:
                self.action_handler(self.engine, action)
            self.engine.step_until(self.engine.env.now + self.dt)
            terminated = self.engine.is_finished or (
                self.engine.env.now >= self.duration and self.engine.metrics.wip.value <= 0
            )

        curr_snap = self.engine.state_snapshot()
        dt = float(curr_snap["time"] - prev_snap["time"])
        reward = self.reward_fn.compute(prev_snap, curr_snap, dt)
        obs = self.obs_builder.build(self.engine)
        truncated = False
        info = {
            "time": float(curr_snap["time"]),
            "action_mask": self.action_mask(),
            "units_produced": curr_snap["units_produced"],
            "wip": curr_snap["wip"],
        }

        if self.record_transitions:
            self.transitions.append(
                {
                    "obs": prev_obs,
                    "action": action,
                    "reward": float(reward),
                    "next_obs": obs,
                    "done": bool(terminated or truncated),
                    "action_mask": prev_mask,
                    "time": float(curr_snap["time"]),
                }
            )

        self._last_snapshot = curr_snap
        self._last_obs = obs
        return obs, float(reward), terminated, truncated, info

    def export_transitions(self, path: str | Path) -> Path:
        """Export recorded ``(obs, action, reward, next_obs, done)`` transitions to ``.npz`` or ``.csv``."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.suffix.casefold() == ".csv":
            rows = [
                {
                    "step": idx,
                    "time": tr["time"],
                    "action": tr["action"],
                    "reward": tr["reward"],
                    "done": tr["done"],
                }
                for idx, tr in enumerate(self.transitions)
            ]
            pd.DataFrame(rows).to_csv(target, index=False)
            return target

        if not self.transitions or self.obs_mode != "vector":
            np.savez(
                target,
                actions=np.asarray([tr["action"] for tr in self.transitions]),
                rewards=np.asarray([tr["reward"] for tr in self.transitions], dtype=np.float32),
                dones=np.asarray([tr["done"] for tr in self.transitions], dtype=bool),
            )
            return target

        np.savez(
            target,
            obs=np.stack([tr["obs"] for tr in self.transitions]),
            actions=np.asarray([tr["action"] for tr in self.transitions]),
            rewards=np.asarray([tr["reward"] for tr in self.transitions], dtype=np.float32),
            next_obs=np.stack([tr["next_obs"] for tr in self.transitions]),
            dones=np.asarray([tr["done"] for tr in self.transitions], dtype=bool),
            action_masks=np.stack([tr["action_mask"] for tr in self.transitions]),
        )
        return target

    def render_html(self, path: str | Path = "outputs/animations/rl_rollout.html") -> Path:
        """Export the current episode rollout to the interactive Phase 4 HTML5 Canvas viewer."""
        if self.engine is None:
            raise PlantConfigurationError("Run an episode before calling render_html().")
        result = self.engine.build_result()
        return result.export_html(path)
