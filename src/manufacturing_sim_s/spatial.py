"""Obstacle-aware spatial pathfinding and aisle navigation graph (A* visibility router)."""

from __future__ import annotations

import heapq
import math
from typing import Any

Point = tuple[float, float]
Rect = tuple[float, float, float, float]  # (x1, y1, x2, y2)


def _point_in_rect(p: Point, r: Rect, eps: float = 1e-6) -> bool:
    return (r[0] + eps) < p[0] < (r[2] - eps) and (r[1] + eps) < p[1] < (r[3] - eps)


def _segment_intersects_rect(p1: Point, p2: Point, r: Rect, eps: float = 1e-6) -> bool:
    """Liang-Barsky exact segment-vs-open-rectangle intersection test."""
    x1, y1 = p1
    x2, y2 = p2
    dx = x2 - x1
    dy = y2 - y1
    rx1, ry1, rx2, ry2 = r[0] + eps, r[1] + eps, r[2] - eps, r[3] - eps
    if rx1 >= rx2 or ry1 >= ry2:
        return False

    t0, t1 = 0.0, 1.0
    for p, q in (
        (-dx, x1 - rx1),
        (dx, rx2 - x1),
        (-dy, y1 - ry1),
        (dy, ry2 - y1),
    ):
        if abs(p) < 1e-12:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return False
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    return False
                if t < t1:
                    t1 = t
    return t0 < t1


def _polyline_length(points: list[Point]) -> float:
    total = 0.0
    for a, b in zip(points, points[1:]):
        total += math.hypot(b[0] - a[0], b[1] - a[1])
    return total


class NavGraph:
    """Obstacle-aware floorplan navigation graph with cached A* shortest paths.

    Builds visibility waypoints around all stationary footprints (expanded by
    ``margin`` feet) plus any user-defined ``plant.aisles`` segments.
    """

    def __init__(self, plant: Any, *, margin: float = 0.5) -> None:
        self.plant = plant
        self.margin = float(margin)
        self.obstacles: list[Rect] = []
        self.waypoints: list[Point] = []
        self._cache: dict[tuple[Point, Point], tuple[list[Point], float]] = {}
        self._build()

    def _clamp(self, x: float, y: float) -> Point:
        pad = min(0.25, self.plant.width * 0.05, self.plant.height * 0.05)
        return (
            min(max(x, pad), self.plant.width - pad),
            min(max(y, pad), self.plant.height - pad),
        )

    def _build(self) -> None:
        self.obstacles = []
        pts: list[Point] = []
        for comp in self.plant.components:
            if not comp.is_stationary:
                continue
            x1, y1 = comp.position
            x2, y2 = x1 + comp.width, y1 + comp.depth
            self.obstacles.append((x1, y1, x2, y2))
            m = self.margin
            for cx, cy in (
                (x1 - m, y1 - m),
                (x2 + m, y1 - m),
                (x1 - m, y2 + m),
                (x2 + m, y2 + m),
            ):
                pts.append(self._clamp(cx, cy))
        for start, end in getattr(self.plant, "aisles", []):
            pts.append(self._clamp(*start))
            pts.append(self._clamp(*end))
            # Add midpoint for smoother aisle routing
            pts.append(self._clamp(0.5 * (start[0] + end[0]), 0.5 * (start[1] + end[1])))

        # Deduplicate waypoints and filter out any point strictly inside an obstacle
        unique: list[Point] = []
        seen: set[tuple[int, int]] = set()
        for pt in pts:
            key = (round(pt[0] * 100), round(pt[1] * 100))
            if key in seen:
                continue
            if any(_point_in_rect(pt, r) for r in self.obstacles):
                continue
            seen.add(key)
            unique.append(pt)
        self.waypoints = unique

    def _is_clear(self, a: Point, b: Point, ignored: set[int]) -> bool:
        for idx, rect in enumerate(self.obstacles):
            if idx in ignored:
                continue
            if _segment_intersects_rect(a, b, rect):
                return False
        return True

    def shortest_path(self, origin: Point, destination: Point) -> tuple[list[Point], float]:
        """Return ``(waypoints, total_distance)`` avoiding all stationary footprints."""
        start = (float(origin[0]), float(origin[1]))
        goal = (float(destination[0]), float(destination[1]))
        if math.hypot(goal[0] - start[0], goal[1] - start[1]) < 1e-9:
            return [start], 0.0

        cache_key = (start, goal)
        if cache_key in self._cache:
            return self._cache[cache_key]

        # Ignore obstacles that contain start or goal (so paths can leave/enter component centers)
        ignored = {
            idx
            for idx, rect in enumerate(self.obstacles)
            if _point_in_rect(start, rect, eps=-1e-6) or _point_in_rect(goal, rect, eps=-1e-6)
        }

        if self._is_clear(start, goal, ignored):
            result = ([start, goal], math.hypot(goal[0] - start[0], goal[1] - start[1]))
            self._cache[cache_key] = result
            return result

        nodes: list[Point] = [start, goal, *self.waypoints]
        n = len(nodes)
        start_idx, goal_idx = 0, 1

        open_heap: list[tuple[float, float, int]] = [
            (math.hypot(goal[0] - start[0], goal[1] - start[1]), 0.0, start_idx)
        ]
        g_score: dict[int, float] = {start_idx: 0.0}
        came_from: dict[int, int] = {}
        closed: set[int] = set()

        while open_heap:
            _, g_curr, u = heapq.heappop(open_heap)
            if u in closed:
                continue
            if u == goal_idx:
                path_indices = [u]
                while u in came_from:
                    u = came_from[u]
                    path_indices.append(u)
                path_indices.reverse()
                poly = [nodes[i] for i in path_indices]
                result = (poly, _polyline_length(poly))
                self._cache[cache_key] = result
                return result
            closed.add(u)
            pu = nodes[u]
            for v in range(n):
                if v in closed or v == u:
                    continue
                pv = nodes[v]
                step = math.hypot(pv[0] - pu[0], pv[1] - pu[1])
                tentative = g_curr + step
                if tentative >= g_score.get(v, float("inf")):
                    continue
                if not self._is_clear(pu, pv, ignored):
                    continue
                g_score[v] = tentative
                came_from[v] = u
                h = math.hypot(goal[0] - pv[0], goal[1] - pv[1])
                heapq.heappush(open_heap, (tentative + h, tentative, v))

        # Fallback to direct segment if geometry leaves no valid corridor
        result = ([start, goal], math.hypot(goal[0] - start[0], goal[1] - start[1]))
        self._cache[cache_key] = result
        return result
