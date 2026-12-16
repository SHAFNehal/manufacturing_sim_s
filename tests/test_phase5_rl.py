"""Phase 5 tests: PlantEnv (event & interval), graph obs, action masking, policy hooks, dataset export."""

from __future__ import annotations

import numpy as np

from manufacturing_sim_s import (
    AGV,
    DynamicRoute,
    Machine,
    Plant,
    PlantEnv,
    Product,
    RewardFunction,
    Sink,
    Source,
)


def _parallel_routing_plant(policy=None) -> Plant:
    plant = Plant("RLRouting", 100, 50)
    src = Source("Src", (4, 20), 6, 6, arrivals=10)
    m1 = Machine("M1", (36, 32), 8, 8, processing_time=18)
    m2 = Machine("M2", (36, 8), 8, 8, processing_time=18)
    snk = Sink("Snk", (78, 20), 6, 6)
    agv = AGV("AGV", (4, 4), speed=25)
    route_dec = DynamicRoute(
        [m1, m2],
        policy=policy,
        continuations={m1: snk, m2: snk},
        name="ParallelRouter",
    )
    prod = Product("Job", [src, route_dec, m1, m2, snk])
    plant.add(src, m1, m2, snk, agv, prod)
    for o, d in ((src, m1), (src, m2), (m1, snk), (m2, snk)):
        plant.connect(o, d, transporter=agv)
    return plant


def test_event_driven_plant_env_determinism_and_export(tmp_path):
    plant = _parallel_routing_plant()
    env = PlantEnv(
        plant,
        duration=100,
        mode="event",
        obs_mode="vector",
        reward_fn=RewardFunction(throughput_weight=10.0, wip_weight=0.01),
        record_traces=True,
    )

    obs1, info1 = env.reset(seed=42)
    assert obs1.dtype == np.float32
    assert info1["action_mask"].tolist() == [True, True]

    # Alternate between M1 (0) and M2 (1)
    total_reward_1 = 0.0
    step_idx = 0
    done = False
    while not done:
        obs, r, term, trunc, info = env.step(step_idx % 2)
        total_reward_1 += r
        step_idx += 1
        done = term or trunc

    assert step_idx >= 10
    assert info["units_produced"] == 10

    # Export transitions to .npz and .csv
    npz_path = env.export_transitions(tmp_path / "traj.npz")
    data = np.load(npz_path)
    assert data["obs"].shape[0] == step_idx
    assert data["actions"].shape[0] == step_idx
    assert data["action_masks"].shape == (step_idx, 2)

    csv_path = env.export_transitions(tmp_path / "traj.csv")
    assert csv_path.exists()

    # Render interactive HTML rollout with embedded decision logs
    html_path = env.render_html(tmp_path / "rollout.html")
    assert html_path.exists()
    html = html_path.read_text(encoding="utf-8")
    assert "dynamic_route" in html

    # Deterministic repeat with same seed produces identical total reward
    env.reset(seed=42)
    total_reward_2 = 0.0
    for i in range(step_idx):
        _, r, term, trunc, _ = env.step(i % 2)
        total_reward_2 += r
        if term or trunc:
            break
    assert np.isclose(total_reward_1, total_reward_2)


def test_interval_plant_env_with_graph_observations():
    plant = _parallel_routing_plant()
    env = PlantEnv(plant, duration=120, mode="interval", dt=20.0, obs_mode="graph")
    obs, info = env.reset(seed=7)
    assert isinstance(obs, dict)
    assert obs["node_features"].shape == (4, 4)
    assert obs["edge_index"].shape[0] == 2
    assert obs["edge_index"].shape[1] == 4
    assert obs["global_features"].shape == (4,)

    steps = 0
    done = False
    while not done and steps < 20:
        obs, reward, term, trunc, info = env.step(0)
        steps += 1
        done = term or trunc
    assert steps >= 6


def test_custom_shortest_queue_policy_outperforms_single_machine():
    class ShortestQueuePolicy:
        def select_action(self, obs, valid_actions, context=None):
            if obs is None:
                return valid_actions[0]
            machines = obs["machines"]
            return min(valid_actions, key=lambda m: machines[m.name]["queue_length"])

    fixed_res = _parallel_routing_plant(policy=None).run(duration=200, seed=5)
    smart_res = _parallel_routing_plant(policy=ShortestQueuePolicy()).run(duration=200, seed=5)
    assert smart_res.average_lead_time < fixed_res.average_lead_time
    assert len(smart_res._metrics.decision_log) > 0
