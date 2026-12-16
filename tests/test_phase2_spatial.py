"""Phase 2 tests: A* obstacle avoidance, ResourcePool dispatching, multi-load batching, home parking."""

from __future__ import annotations

import math

from manufacturing_sim_s import (
    AGV,
    Buffer,
    Machine,
    NavGraph,
    Plant,
    Product,
    ResourcePool,
    Sink,
    Source,
)
from manufacturing_sim_s.spatial import _segment_intersects_rect


def test_astar_path_avoids_blocking_obstacle():
    """A* shortest path must route around a stationary obstacle without intersecting it."""
    plant = Plant("ObstacleFloor", 100, 60, distance_method="astar")
    src = Source("Src", (4, 25), 6, 10, arrivals=60)
    blocker = Buffer("Blocker", (40, 15), 16, 30, capacity=10)
    snk = Sink("Snk", (84, 25), 6, 10)
    agv = AGV("AGV", (4, 4), speed=10)
    p = Product("A", [src, snk])
    plant.add(src, blocker, snk, agv, p)
    plant.connect(src, snk, transporter=agv)

    waypoints, dist = plant.path(src, snk)
    straight = math.hypot(snk.center[0] - src.center[0], snk.center[1] - src.center[1])
    assert len(waypoints) > 2
    assert dist > straight

    blocker_rect = (
        blocker.position[0],
        blocker.position[1],
        blocker.position[0] + blocker.width,
        blocker.position[1] + blocker.depth,
    )
    for a, b in zip(waypoints, waypoints[1:]):
        assert not _segment_intersects_rect(a, b, blocker_rect)

    res = plant.run(duration=120, seed=1)
    assert res.units_produced == 2
    assert len(res._metrics.transporters["AGV"].path[0]["waypoints"]) >= 2


def test_resource_pool_nearest_idle_dispatch():
    """ResourcePool with nearest_idle selects the closer idle AGV."""
    plant = Plant("PoolDispatch", 120, 40)
    src = Source("Src", (4, 15), 6, 6, arrivals=40)
    m = Machine("M", (54, 15), 8, 8, processing_time=5)
    snk = Sink("Snk", (100, 15), 6, 6)
    agv_near = AGV("AGV_Near", (4, 4), speed=10)
    agv_far = AGV("AGV_Far", (100, 4), speed=10)
    pool = ResourcePool("AGV_Pool", [agv_near, agv_far], dispatch_rule="nearest_idle")
    p = Product("A", [src, m, snk])
    plant.add(src, m, snk, pool, p)
    plant.connect(src, m, pool=pool)
    plant.connect(m, snk, pool=pool)

    res = plant.run(duration=120, seed=1)
    assert res.units_produced == 3
    tm = res.transporter_metrics.set_index("transporter")
    # Near AGV starts right at Src so it gets dispatched first for Src -> M
    assert tm.loc["AGV_Near", "loaded_travel_distance"] > 0


def test_multiload_agv_batches_multiple_parts_per_trip():
    """An AGV with capacity=3 and dwell_time batches parts into fewer trips."""
    plant = Plant("BatchAGV", 100, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=10, batch_size=3)
    m = Machine("M", (36, 10), 6, 6, processing_time=5)
    snk = Sink("Snk", (74, 10), 4, 4)
    agv = AGV("BigAGV", (2, 2), speed=10, capacity=3, dwell_time=1.0)
    p = Product("A", [src, m, snk])
    plant.add(src, m, snk, agv, p)
    plant.connect(src, m, transporter=agv)
    plant.connect(m, snk, transporter=agv)

    res = plant.run(duration=30, seed=1)
    assert res.units_produced == 9
    # 9 parts carried in batches of 3 on Src->M means ~3 loaded legs instead of 9
    loaded_legs = [seg for seg in res._metrics.transporters["BigAGV"].path if seg["loaded"]]
    assert len(loaded_legs) < 15


def test_home_zone_parking_returns_idle_agv():
    """AGV with home_position and return_to_home_after returns to staging when idle."""
    plant = Plant("HomeZone", 100, 30)
    src = Source("Src", (2, 10), 4, 4, arrivals=200)
    m = Machine("M", (36, 10), 6, 6, processing_time=5)
    snk = Sink("Snk", (74, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=20, home_position=(2.0, 2.0), return_to_home_after=5.0)
    p = Product("A", [src, m, snk])
    plant.add(src, m, snk, agv, p)
    plant.connect(src, m, transporter=agv)
    plant.connect(m, snk, transporter=agv)

    res = plant.run(duration=100, seed=1)
    assert res.units_produced == 1
    last_seg = res._metrics.transporters["AGV"].path[-1]
    assert last_seg["to_position"] == (2.0, 2.0)
    assert last_seg["loaded"] is False
