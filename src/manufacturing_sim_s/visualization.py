"""Matplotlib plant, animation, and analytical visualizations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from math import dist
from typing import Any

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FFMpegWriter, FuncAnimation, PillowWriter
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Patch, Rectangle

from .components import AGV, Buffer, Conveyor, Forklift, Machine, PhysicalComponent, Sink, Source, Worker


COMPONENT_COLORS = {
    Source: "#8dd3c7",
    Machine: "#80b1d3",
    Buffer: "#fdb462",
    Conveyor: "#b3c7cd",
    Sink: "#b3de69",
    Worker: "#bc80bd",
    Forklift: "#fccde5",
    AGV: "#d9d9d9",
}
MACHINE_STATE_COLORS = {
    "PROCESSING": "#2ca02c",
    "SETUP": "#1f77b4",
    "DOWN": "#8c1d18",
    "OFF_SHIFT": "#b0bec5",
    "BLOCKED": "#d62728",
    "STARVED": "#ffbf00",
    "WAITING_FOR_WORKER": "#9467bd",
    "IDLE": "#9e9e9e",
}


def visualize_plant(
    plant: Any,
    product: str | Any | None = None,
    *,
    flow_intensity: bool = False,
    ax: Any = None,
    title: str | None = None,
    show_mobile: bool = True,
    show_legend: bool = True,
) -> tuple[Any, Any]:
    """Draw plant boundary, physical footprints, queues, and route arrows."""
    if ax is None:
        figure, ax = plt.subplots(figsize=(10, 6))
    else:
        figure = ax.figure
    ax.set_xlim(0, plant.width)
    ax.set_ylim(0, plant.height)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("x position (ft)")
    ax.set_ylabel("y position (ft)")
    ax.set_title(title or plant.name)
    ax.add_patch(Rectangle((0, 0), plant.width, plant.height, fill=False, lw=2.2, color="black"))
    for component in plant.components:
        if not component.is_stationary:
            if not show_mobile:
                continue
            x, y = component.center
            marker = "s" if isinstance(component, (Forklift, AGV)) else "o"
            ax.scatter([x], [y], c=[_color(component)], marker=marker, s=45, zorder=5)
            ax.text(x, y + 1.2, component.name, ha="center", va="bottom", fontsize=7)
            continue
        x, y = component.position
        rectangle = Rectangle(
            (x, y), component.width, component.depth,
            facecolor=_color(component), edgecolor="#333333", alpha=0.8, zorder=2
        )
        ax.add_patch(rectangle)
        ax.text(
            x + component.width / 2,
            y + component.depth / 2,
            component.name,
            ha="center",
            va="center",
            fontsize=8,
            zorder=3,
        )
        if isinstance(component, Machine):
            qx = min(plant.width - 2, x + component.width + 0.5)
            qy = y
            ax.add_patch(
                Rectangle((qx, qy), 1.5, component.depth, facecolor="white", edgecolor="#555", hatch="//", zorder=1)
            )
            ax.text(qx + 0.75, qy + component.depth / 2, "Q", ha="center", va="center", fontsize=7)
    routes = _selected_edges(plant, product)
    for origin, destination, product_name in routes:
        if origin is destination:
            continue
        width = 1.2
        if flow_intensity and plant.last_result is not None:
            values = plant.last_result._metrics.flow.get((origin.name, destination.name, product_name))
            if values:
                width = 1 + np.log1p(values["trips"])
        arrow = FancyArrowPatch(
            origin.center,
            destination.center,
            arrowstyle="-|>",
            mutation_scale=10,
            color="#444444",
            linewidth=width,
            alpha=0.65,
            zorder=1,
        )
        ax.add_patch(arrow)
    if show_legend:
        colors = {type(component).__name__: _color(component) for component in plant.components}
        handles = [
            Patch(facecolor=color, edgecolor="#333333", label=kind)
            for kind, color in colors.items()
        ]
        if routes:
            handles.append(Line2D([0], [0], color="#444444", lw=1.5, label="Product route"))
        _legend_above(ax, handles=handles)
    ax.grid(alpha=0.18)
    figure.tight_layout(rect=(0, 0, 1, 0.86 if show_legend else 1))
    return figure, ax


def _selected_edges(plant: Any, product: str | Any | None) -> list[tuple[Any, Any, str]]:
    if product is None:
        products = plant.products
    else:
        name = product.name if hasattr(product, "name") else str(product)
        products = [item for item in plant.products if item.name == name]
        if not products:
            raise KeyError(f"No Product named {name!r}.")
    edges = []
    for item in products:
        for origin, destination in plant._possible_edges(item):
            edges.append((origin, destination, item.name))
    return edges


def _color(component: Any) -> str:
    for kind, color in COMPONENT_COLORS.items():
        if isinstance(component, kind):
            return color
    return "#dddddd"


@dataclass
class AnimationArtifacts:
    """A notebook-displayable animation and its default exported files."""

    animation: FuncAnimation
    figure: Any
    gif_path: Path | None
    mp4_path: Path | None

    def _repr_html_(self) -> str:
        return self.animation.to_jshtml()


def animate_result(
    result: Any,
    *,
    playback_speed: float = 1.0,
    frames: int = 120,
    fps: int = 20,
    save: bool = True,
    output_dir: str | Path | None = None,
) -> AnimationArtifacts:
    """Animate Parts/resources/states and save GIF and MP4 by default."""
    if playback_speed <= 0 or frames < 2 or fps <= 0:
        raise ValueError("playback_speed, frames, and fps must be positive (frames >= 2).")
    plant = result.plant
    figure, ax = visualize_plant(
        plant, title=f"{plant.name} — simulation", show_mobile=False, show_legend=False
    )
    part_points = ax.scatter([], [], s=24, c="#e41a1c", label="WIP Parts", zorder=9)
    resource_points = ax.scatter([], [], s=55, c="#984ea3", marker="D", zorder=10)
    _legend_above(
        ax,
        handles=[
            Line2D([0], [0], marker="o", color="none", markerfacecolor="#e41a1c", label="WIP Part"),
            Line2D([0], [0], marker="D", color="none", markerfacecolor="#984ea3", label="Worker empty"),
            Line2D([0], [0], marker="D", color="none", markerfacecolor="#e66101", label="Worker loaded"),
            Line2D([0], [0], marker="D", color="none", markerfacecolor="#666666", label="Equipment empty"),
            Line2D([0], [0], marker="D", color="none", markerfacecolor="#1b9e77", label="Equipment loaded"),
        ],
    )
    queue_texts: dict[str, Any] = {}
    machine_patches: dict[str, Any] = {}
    machine_state_texts: dict[str, Any] = {}
    for component in plant.components:
        if isinstance(component, Machine):
            machine_patches[component.name] = next(
                patch
                for patch in ax.patches
                if isinstance(patch, Rectangle)
                and np.allclose(patch.get_xy(), component.position)
                and np.isclose(patch.get_width(), component.width)
            )
            queue_texts[component.name] = ax.text(
                min(plant.width - 1.25, component.position[0] + component.width + 1.25),
                component.position[1] + component.depth / 2,
                "0",
                ha="center",
                va="center",
                fontsize=8,
                zorder=8,
            )
            machine_state_texts[component.name] = ax.text(
                component.center[0],
                component.position[1] + 0.8,
                "STARVED",
                ha="center",
                va="bottom",
                fontsize=5.5,
                fontweight="bold",
                zorder=8,
            )
    times = np.linspace(0, result.elapsed_time, frames)
    interval = 1000 / fps / playback_speed

    def update(time_value: float) -> tuple[Any, ...]:
        part_positions = []
        for part in result.parts:
            if part.created_time <= time_value and (
                (part.completion_time is None or time_value < part.completion_time)
                and (part.scrapped_time is None or time_value < part.scrapped_time)
            ):
                part_positions.append(_part_position(result, part, time_value))
        part_points.set_offsets(np.asarray(part_positions) if part_positions else np.empty((0, 2)))
        mobile_positions = []
        mobile_colors = []
        for component in plant.components:
            if not isinstance(component, (Worker, Forklift, AGV)):
                continue
            position, loaded, combined = _resource_position_state(
                result, component.name, component.center, time_value
            )
            if isinstance(component, Worker) and combined:
                continue
            mobile_positions.append(position)
            if isinstance(component, Worker):
                mobile_colors.append("#e66101" if loaded else "#984ea3")
            else:
                mobile_colors.append("#1b9e77" if loaded else "#666666")
        resource_points.set_offsets(
            np.asarray(mobile_positions) if mobile_positions else np.empty((0, 2))
        )
        resource_points.set_color(mobile_colors or ["#984ea3"])
        for machine in [item for item in plant.components if isinstance(item, Machine)]:
            state = _value_at(result._metrics.machines[machine.name].state_timeline, time_value)
            machine_patches[machine.name].set_facecolor(MACHINE_STATE_COLORS.get(state, "#9e9e9e"))
            machine_state_texts[machine.name].set_text(state)
            queue = _value_at(result._metrics.machines[machine.name].queue.timeline, time_value)
            queue_texts[machine.name].set_text(str(int(queue)))
        produced = int(_value_at(result._metrics.completed_timeline, time_value))
        wip = int(_value_at(result._metrics.wip.timeline, time_value))
        scrap = int(_value_at(result._metrics.scrap_timeline, time_value))
        ax.set_title(
            f"{plant.name} | time {time_value:,.0f} s | Units Produced {produced} | WIP {wip} | Scrap {scrap}"
        )
        return (
            part_points,
            resource_points,
            *queue_texts.values(),
            *machine_patches.values(),
            *machine_state_texts.values(),
        )

    animation = FuncAnimation(
        figure, update, frames=times, interval=interval, blit=False, repeat=True
    )
    gif_path: Path | None = None
    mp4_path: Path | None = None
    if save:
        target = Path(output_dir or plant.output_dir / "animations")
        target.mkdir(parents=True, exist_ok=True)
        stem = "".join(
            character if character.isalnum() or character in {"-", "_"} else "_"
            for character in result.scenario_name.casefold()
        ).strip("_")
        gif_path = target / f"{stem}.gif"
        mp4_path = target / f"{stem}.mp4"
        animation.save(gif_path, writer=PillowWriter(fps=fps))
        try:
            import imageio_ffmpeg

            matplotlib.rcParams["animation.ffmpeg_path"] = imageio_ffmpeg.get_ffmpeg_exe()
            animation.save(mp4_path, writer=FFMpegWriter(fps=fps))
        except Exception as exc:
            raise RuntimeError(
                f"GIF saved to {gif_path}, but MP4 export failed: {exc}. "
                "Verify imageio-ffmpeg is installed."
            ) from exc
    return AnimationArtifacts(animation, figure, gif_path, mp4_path)


def snapshot_result(result: Any, at: float, *, ax: Any = None) -> tuple[Any, Any]:
    """Draw reconstructed WIP and mobile-resource positions at one time."""
    if not 0 <= at <= result.elapsed_time:
        raise ValueError(f"Snapshot time must be between 0 and {result.elapsed_time:g} seconds.")
    figure, ax = visualize_plant(
        result.plant,
        ax=ax,
        title=f"{result.scenario_name} at {at:,.0f} s",
        show_mobile=False,
        show_legend=False,
    )
    _legend_above(
        ax,
        handles=[
            Line2D([0], [0], marker="o", color="none", markerfacecolor="#e41a1c", label="WIP Part"),
            Line2D([0], [0], marker="D", color="none", markerfacecolor="#984ea3", label="Worker empty"),
            Line2D([0], [0], marker="D", color="none", markerfacecolor="#e66101", label="Worker loaded"),
            Line2D([0], [0], marker="D", color="none", markerfacecolor="#666666", label="Equipment empty"),
            Line2D([0], [0], marker="D", color="none", markerfacecolor="#1b9e77", label="Equipment loaded"),
        ],
    )
    positions = [
        _part_position(result, part, at)
        for part in result.parts
        if part.created_time <= at
        and (part.completion_time is None or at < part.completion_time)
        and (part.scrapped_time is None or at < part.scrapped_time)
    ]
    if positions:
        x, y = zip(*positions)
        ax.scatter(x, y, c="#e41a1c", s=24, zorder=9, label="WIP Parts")
    for component in result.plant.components:
        if isinstance(component, (Worker, Forklift, AGV)):
            position, loaded, combined = _resource_position_state(
                result, component.name, component.center, at
            )
            if isinstance(component, Worker) and combined:
                continue
            color = (
                "#e66101" if isinstance(component, Worker) and loaded
                else "#984ea3" if isinstance(component, Worker)
                else "#1b9e77" if loaded
                else "#666666"
            )
            ax.scatter(*position, c=color, marker="D", s=50, zorder=10)
            ax.text(position[0], position[1] + 1, component.name, ha="center", fontsize=6)
    for machine in [item for item in result.plant.components if isinstance(item, Machine)]:
        state = _value_at(result._metrics.machines[machine.name].state_timeline, at)
        queue = int(_value_at(result._metrics.machines[machine.name].queue.timeline, at))
        ax.text(
            machine.center[0], machine.position[1] + 0.7,
            f"{state}\nQueue {queue}", ha="center", va="bottom", fontsize=5.5, fontweight="bold", zorder=8,
        )
    produced = int(_value_at(result._metrics.completed_timeline, at))
    wip = int(_value_at(result._metrics.wip.timeline, at))
    scrap = int(_value_at(result._metrics.scrap_timeline, at))
    ax.set_title(
        f"{result.scenario_name} at {at:,.0f} s | Units Produced {produced} | WIP {wip} | Scrap {scrap}"
    )
    return figure, ax


def _part_position(result: Any, part: Any, at: float) -> tuple[float, float]:
    position = part.product.route[0].center
    components = {item.name: item for item in result.plant.components}
    moves = [event for event in part.history if event["event_type"] == "transport_end"]
    for event in moves:
        end = float(event["timestamp"])
        start = end - float(event["duration"])
        origin = components[event["from_location"]].center
        destination = components[event["to_location"]].center
        if at >= end:
            position = destination
        elif start <= at < end:
            if event.get("legs"):
                position = origin
                for depart, arrive, points in event["legs"]:
                    if at < depart:
                        break
                    if at < arrive:
                        return _along_path(points, (at - depart) / (arrive - depart))
                    position = points[-1]
                return position
            fraction = (at - start) / (end - start) if end > start else 1.0
            return _interpolate(origin, destination, fraction)
        else:
            break
    return position


def _resource_position_state(
    result: Any, name: str, initial: tuple[float, float], at: float
) -> tuple[tuple[float, float], bool, bool]:
    metrics = result._metrics.workers.get(name) or result._metrics.transporters.get(name)
    position = initial
    if metrics is None:
        return position, False, False
    for path in metrics.path:
        if at >= path["end"]:
            position = tuple(path["to_position"])
        elif path["start"] <= at < path["end"]:
            fraction = (at - path["start"]) / (path["end"] - path["start"])
            return (
                _along_path(path.get("waypoints") or [path["from_position"], path["to_position"]], fraction),
                bool(path["loaded"]),
                bool(path.get("combined_with")),
            )
        else:
            break
    return position, False, False


def _along_path(points, fraction):
    lengths = [dist(a, b) for a, b in zip(points, points[1:])]
    remaining = sum(lengths) * fraction
    for a, b, length in zip(points, points[1:], lengths):
        if length and remaining <= length:
            return _interpolate(a, b, remaining / length)
        remaining -= length
    return points[-1]


def _interpolate(a: tuple[float, float], b: tuple[float, float], fraction: float) -> tuple[float, float]:
    return a[0] + (b[0] - a[0]) * fraction, a[1] + (b[1] - a[1]) * fraction


def _value_at(timeline: list[tuple[float, Any]], at: float) -> Any:
    value = timeline[0][1]
    for timestamp, candidate in timeline:
        if timestamp > at:
            break
        value = candidate
    return value


def _save_figure(figure: Any, path: str | Path | None) -> None:
    if path is not None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(target, dpi=150, bbox_inches="tight")


def _legend_above(ax: Any, *, handles: list[Any] | None = None) -> None:
    """Place a compact legend above the plot in one centered row."""
    if handles is None:
        handles, labels = ax.get_legend_handles_labels()
    else:
        labels = [handle.get_label() for handle in handles]
    if not handles:
        return
    ax.legend(
        handles,
        labels,
        loc="lower center",
        bbox_to_anchor=(0.5, 1.12),
        ncol=len(handles),
        frameon=False,
        borderaxespad=0,
        fontsize="small",
    )
    ax.figure.subplots_adjust(top=0.78)


def plot_queue_lengths(result: Any, *, path: str | Path | None = None) -> tuple[Any, Any]:
    figure, ax = plt.subplots(figsize=(9, 4))
    for name, values in result._metrics.machines.items():
        times, queue = zip(*values.queue.timeline)
        ax.step(times, queue, where="post", label=name)
    ax.set(title="Machine Queue Length over Time", xlabel="Time (s)", ylabel="Parts")
    _legend_above(ax)
    ax.grid(alpha=0.2)
    _save_figure(figure, path)
    return figure, ax


def plot_wip(result: Any, *, path: str | Path | None = None) -> tuple[Any, Any]:
    figure, ax = plt.subplots(figsize=(9, 4))
    times, values = zip(*result._metrics.wip.timeline)
    ax.step(times, values, where="post")
    ax.set(title="Work in Process over Time", xlabel="Time (s)", ylabel="Parts")
    ax.grid(alpha=0.2)
    _save_figure(figure, path)
    return figure, ax


def plot_cumulative_production(result: Any, *, path: str | Path | None = None) -> tuple[Any, Any]:
    figure, ax = plt.subplots(figsize=(9, 4))
    times, values = zip(*result._metrics.completed_timeline)
    ax.step(times, values, where="post")
    ax.set(title="Cumulative Units Produced", xlabel="Time (s)", ylabel="Good units")
    ax.grid(alpha=0.2)
    _save_figure(figure, path)
    return figure, ax


def plot_utilization(result: Any, *, path: str | Path | None = None) -> tuple[Any, Any]:
    frame = result.machine_metrics
    figure, ax = plt.subplots(figsize=(9, 4))
    if not frame.empty:
        ax.bar(frame["machine"], 100 * frame["elapsed_utilization"])
    ax.set(title="Machine Elapsed Utilization", ylabel="Utilization (%)", xlabel="Machine")
    ax.tick_params(axis="x", rotation=25)
    _save_figure(figure, path)
    return figure, ax


def plot_lead_times(result: Any, *, path: str | Path | None = None) -> tuple[Any, Any]:
    frame = result.part_metrics.dropna(subset=["lead_time"])
    figure, ax = plt.subplots(figsize=(8, 4))
    groups = [group["lead_time"].to_numpy() for _, group in frame.groupby("product")]
    labels = [name for name, _ in frame.groupby("product")]
    if groups:
        ax.boxplot(groups, tick_labels=labels)
    ax.set(title="Lead Time by Product", ylabel="Lead time (s)", xlabel="Product")
    _save_figure(figure, path)
    return figure, ax


def plot_machine_states(result: Any, *, path: str | Path | None = None) -> tuple[Any, Any]:
    frame = result.machine_metrics
    figure, ax = plt.subplots(figsize=(9, 5))
    columns = {
        "processing_time": "PROCESSING",
        "blocked_time": "BLOCKED",
        "starved_time": "STARVED",
        "waiting_for_worker_time": "WAITING_FOR_WORKER",
        "idle_time": "IDLE",
    }
    if not frame.empty:
        bottom = np.zeros(len(frame))
        for column, label in columns.items():
            if column not in frame.columns:
                continue
            values = frame[column].to_numpy()
            ax.bar(
                frame["machine"],
                values,
                bottom=bottom,
                label=label,
                color=MACHINE_STATE_COLORS[label],
            )
            bottom += values
    ax.set(title="Machine State Time", ylabel="Slot-seconds", xlabel="Machine")
    _legend_above(ax)
    _save_figure(figure, path)
    return figure, ax


def plot_travel(result: Any, *, path: str | Path | None = None) -> tuple[Any, Any]:
    frame = result.product_metrics
    figure, ax = plt.subplots(figsize=(8, 4))
    if not frame.empty:
        ax.bar(frame["product"], frame["total_travel_distance"])
    ax.set(title="Material Travel by Product", ylabel="Distance (ft)", xlabel="Product")
    _save_figure(figure, path)
    return figure, ax


def spaghetti_diagram(
    result: Any, *, product: str | None = None, path: str | Path | None = None
) -> tuple[Any, Any]:
    figure, ax = visualize_plant(result.plant, product=product, title="Material-Flow Spaghetti Diagram")
    frame = result.from_to_matrix
    if product is not None and not frame.empty:
        frame = frame[frame["Product"] == product]
    by_name = {item.name: item for item in result.plant.components}
    maximum = frame["Trips"].max() if not frame.empty else 1
    for _, row in frame.iterrows():
        width = 1 + 7 * row["Trips"] / maximum
        ax.plot(
            [by_name[row["From"]].center[0], by_name[row["To"]].center[0]],
            [by_name[row["From"]].center[1], by_name[row["To"]].center[1]],
            linewidth=width,
            alpha=0.45,
            color="#e41a1c",
        )
    _save_figure(figure, path)
    return figure, ax


def worker_spaghetti_diagram(
    result: Any, *, worker: str | None = None, path: str | Path | None = None
) -> tuple[Any, Any]:
    figure, ax = visualize_plant(
        result.plant, title="Worker Movement Spaghetti Diagram", show_legend=False
    )
    for name, values in result._metrics.workers.items():
        if worker is not None and name != worker:
            continue
        for movement in values.path:
            origin, destination = movement["from_position"], movement["to_position"]
            ax.plot(
                [origin[0], destination[0]], [origin[1], destination[1]],
                color="#377eb8" if movement["loaded"] else "#999999",
                linestyle="-" if movement["loaded"] else "--",
                alpha=0.45,
            )
    _legend_above(
        ax,
        handles=[
            Line2D([0], [0], color="#377eb8", lw=2, label="Loaded movement"),
            Line2D([0], [0], color="#999999", lw=2, ls="--", label="Empty movement"),
        ],
    )
    _save_figure(figure, path)
    return figure, ax


def plot_replications(replications: Any, *, metric: str, path: str | Path | None = None) -> tuple[Any, Any]:
    row = replications.summary.set_index("metric").loc[metric]
    figure, ax = plt.subplots(figsize=(5, 4))
    error = [[row["mean"] - row["ci_95_low"]], [row["ci_95_high"] - row["mean"]]]
    ax.errorbar([metric], [row["mean"]], yerr=error, fmt="o", capsize=7)
    ax.set(title=f"{metric}: Mean and 95% CI", ylabel="Value")
    _save_figure(figure, path)
    return figure, ax


def plot_scenario_comparison(comparison: Any, *, metric: str, path: str | Path | None = None) -> tuple[Any, Any]:
    results = comparison.results
    figure, ax = plt.subplots(figsize=(8, 4))
    ax.bar([item.scenario_name for item in results], [getattr(item, metric) for item in results])
    ax.set(title=f"Scenario Comparison: {metric}", xlabel="Scenario", ylabel="Value")
    ax.tick_params(axis="x", rotation=20)
    _save_figure(figure, path)
    return figure, ax


def plot_gantt(
    result: Any,
    *,
    resources: list[str] | None = None,
    start: float | None = None,
    end: float | None = None,
    path: str | Path | None = None,
) -> tuple[Any, Any]:
    """Plot a horizontal Gantt chart of Machine states and Worker travel intervals."""
    t0 = result.warm_up if start is None else float(start)
    t1 = result.elapsed_time if end is None else float(end)
    rows: list[tuple[str, list[tuple[float, float, str]]]] = []

    for name, m in result._metrics.machines.items():
        if resources is not None and name not in resources:
            continue
        tl = sorted(m.state_timeline, key=lambda item: item[0])
        intervals: list[tuple[float, float, str]] = []
        for idx, (ts, state) in enumerate(tl):
            nxt = tl[idx + 1][0] if idx + 1 < len(tl) else t1
            a = max(t0, ts)
            b = min(t1, nxt)
            if b > a:
                intervals.append((a, b - a, state))
        rows.append((name, intervals))

    for name, w in result._metrics.workers.items():
        if resources is not None and name not in resources:
            continue
        intervals = []
        for seg in w.path:
            a = max(t0, float(seg["start"]))
            b = min(t1, float(seg["end"]))
            if b > a:
                intervals.append((a, b - a, "LOADED_MOVE" if seg["loaded"] else "EMPTY_MOVE"))
        rows.append((f"Worker: {name}", intervals))

    height = max(3.5, 0.55 * max(1, len(rows)) + 1.5)
    figure, ax = plt.subplots(figsize=(10, height))
    palette = {
        **MACHINE_STATE_COLORS,
        "LOADED_MOVE": "#e66101",
        "EMPTY_MOVE": "#999999",
    }
    seen_states: list[str] = []
    for y_idx, (label, intervals) in enumerate(rows):
        for seg_start, seg_dur, state in intervals:
            ax.barh(y_idx, seg_dur, left=seg_start, height=0.6, color=palette.get(state, "#cccccc"))
            if state not in seen_states:
                seen_states.append(state)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r[0] for r in rows])
    ax.set_xlim(t0, max(t1, t0 + 1.0))
    ax.set(title=f"Resource Gantt Chart — {result.scenario_name}", xlabel="Time (s)")
    ax.grid(axis="x", alpha=0.2)
    handles = [Patch(facecolor=palette.get(s, "#cccccc"), label=s) for s in seen_states]
    _legend_above(ax, handles=handles)
    _save_figure(figure, path)
    return figure, ax


def plot_welch(
    replications: Any,
    *,
    metric: str = "wip",
    window: int = 5,
    num_points: int = 100,
    path: str | Path | None = None,
) -> tuple[Any, Any]:
    """Plot Welch's moving average across replications to diagnose warm-up duration."""
    max_t = min(r.elapsed_time for r in replications.results)
    grid = np.linspace(0.0, max_t, max(10, int(num_points)))
    curves = []
    for res in replications.results:
        tl = res._metrics.wip.timeline if metric == "wip" else res._metrics.completed_timeline
        vals = [float(_value_at(tl, float(t))) for t in grid]
        curves.append(vals)
    ensemble_mean = np.mean(np.asarray(curves, dtype=float), axis=0)
    w = max(1, int(window))
    smoothed = np.convolve(ensemble_mean, np.ones(w) / w, mode="same")

    figure, ax = plt.subplots(figsize=(9, 4))
    ax.plot(grid, ensemble_mean, alpha=0.35, label="Ensemble mean")
    ax.plot(grid, smoothed, lw=2.0, label=f"Welch moving average (w={w})")
    ax.set(title=f"Welch Warm-Up Diagnostic ({metric})", xlabel="Time (s)", ylabel=metric)
    ax.grid(alpha=0.2)
    _legend_above(ax)
    _save_figure(figure, path)
    return figure, ax
