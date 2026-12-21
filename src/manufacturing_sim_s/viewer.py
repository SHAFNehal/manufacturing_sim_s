"""Self-contained interactive 2D HTML5 Canvas simulation viewer (zero external dependencies)."""

from __future__ import annotations

import json
from html import escape
import webbrowser
from pathlib import Path
from typing import Any

from ._branding import logo_html
from .components import AGV, Buffer, Combiner, Conveyor, Forklift, Machine, Separator, Sink, Source, Worker


def build_viewer_payload(result: Any) -> dict[str, Any]:
    """Serialize a :class:`SimulationResult` into a compact JSON payload for the HTML5 viewer."""
    plant = result.plant
    stationary = []
    mobile = []
    comp_by_name = {c.name: c for c in plant.components}

    phases = {}
    for row in result._metrics.station_events:
        if row["end"] > row["start"]:
            phases.setdefault(row["machine"], {}).setdefault(row["slot"], []).extend([
                [row["start"], row["phase"]], [row["end"], ""]])
    for comp in plant.components:
        if comp.is_stationary:
            kind = type(comp).__name__
            entry: dict[str, Any] = {
                "name": comp.name,
                "kind": kind,
                "x": comp.position[0],
                "y": comp.position[1],
                "w": comp.width,
                "h": comp.depth,
                "cx": comp.center[0],
                "cy": comp.center[1],
            }
            if isinstance(comp, Machine):
                m = result._metrics.machines[comp.name]
                entry["profile"] = type(comp.equipment).__name__ if comp.equipment else ""
                entry["phases"] = [[[0, ""], *sorted(rows, key=lambda x: x[0])]
                                   for rows in phases.get(comp.name, {}).values()]
                entry["capacity"] = comp.capacity
                entry["state_timeline"] = [[round(t, 3), s] for t, s in m.state_timeline]
                entry["queue_timeline"] = [[round(t, 3), int(v)] for t, v in m.queue.timeline]
            elif isinstance(comp, Buffer):
                b = result._metrics.buffers[comp.name]
                entry["capacity"] = comp.capacity
                entry["occ_timeline"] = [[round(t, 3), int(v)] for t, v in b.occupancy.timeline]
            elif isinstance(comp, Conveyor):
                entry["speed"] = comp.speed
                entry["capacity"] = comp.capacity
            stationary.append(entry)
        else:
            kind = type(comp).__name__
            metrics_obj = (
                result._metrics.workers.get(comp.name)
                if isinstance(comp, Worker)
                else result._metrics.transporters.get(comp.name)
            )
            segs = []
            if metrics_obj is not None:
                for seg in metrics_obj.path:
                    wps = seg.get("waypoints") or [seg["from_position"], seg["to_position"]]
                    segs.append(
                        {
                            "s": round(float(seg["start"]), 3),
                            "e": round(float(seg["end"]), 3),
                            "wps": [[round(float(p[0]), 2), round(float(p[1]), 2)] for p in wps],
                            "loaded": bool(seg["loaded"]),
                            "combined": bool(seg.get("combined_with")),
                        }
                    )
            mobile.append(
                {
                    "name": comp.name,
                    "kind": kind,
                    "cx": comp.center[0],
                    "cy": comp.center[1],
                    "speed": comp.speed,
                    "segs": segs,
                }
            )

    # Directed route edges
    edges = []
    for prod in plant.products:
        for o, d in plant._possible_edges(prod):
            if o is not d:
                edges.append(
                    {
                        "from": [round(o.center[0], 2), round(o.center[1], 2)],
                        "to": [round(d.center[0], 2), round(d.center[1], 2)],
                        "product": prod.name,
                    }
                )

    trips = {(m["name"], seg["e"]): seg for m in mobile for seg in m["segs"] if seg["loaded"]}
    # Compact part trajectories
    parts_data = []
    for part in result.parts:
        terminal = (
            part.completion_time
            if part.completion_time is not None
            else (
                part.scrapped_time
                if part.scrapped_time is not None
                else part.attributes.get("_consumed_at", result.elapsed_time)
            )
        )
        start_comp = part.product.route[-1] if ("stock_lot" in part.attributes and
                                                isinstance(part.product.route[0], Combiner)) else part.product.route[0]
        if part.attributes.get("_converted") and part.history:
            start_comp = comp_by_name.get(part.history[0].get("resource"), start_comp)
        moves = []
        for ev in part.history:
            if ev["event_type"] == "transport_end":
                if ev.get("legs"):
                    for start, end, waypoints in ev["legs"]:
                        points = [[round(x, 2), round(y, 2)] for x, y in waypoints]
                        moves.append([round(start, 3), round(end, 3), *points[0], *points[-1], points])
                    continue
                end_t = float(ev["timestamp"])
                start_t = end_t - float(ev["duration"])
                o_comp = comp_by_name.get(ev["from_location"])
                d_comp = comp_by_name.get(ev["to_location"])
                if o_comp and d_comp:
                    trip = trips.get((ev.get("resource"), round(end_t, 3)))
                    if trip:
                        start_t = trip["s"]
                    moves.append(
                        [
                            round(start_t, 3),
                            round(end_t, 3),
                            round(o_comp.center[0], 2),
                            round(o_comp.center[1], 2),
                            round(d_comp.center[0], 2),
                            round(d_comp.center[1], 2),
                            trip["wps"] if trip else None,
                        ]
                    )
        parts_data.append(
            {
                "id": part.part_id,
                "lineage": " · ".join(str(x) for x in (part.attributes.get("order"), part.attributes.get("lot"),
                    part.attributes.get("stock_lot"), part.attributes.get("container"), *part.attributes.get("from_parts", [])) if x),
                "product": part.product.name,
                "t0": round(float(part.created_time), 3),
                "t1": round(float(terminal), 3),
                "x0": round(float(start_comp.center[0]), 2),
                "y0": round(float(start_comp.center[1]), 2),
                "moves": moves,
                "events": [[round(ev["timestamp"], 3), ev["event_type"], ev.get("resource", "")]
                           for ev in part.history],
            }
        )

    mm = result.machine_metrics
    machine_util = (
        {row["machine"]: round(float(row["elapsed_utilization"]) * 100, 1) for _, row in mm.iterrows()}
        if not mm.empty
        else {}
    )

    decisions = [
        {
            "t": round(float(d.get("timestamp", 0.0)), 3),
            "type": str(d.get("decision_type", "policy")),
            "info": {k: v for k, v in d.items() if k not in {"timestamp", "decision_type"}},
        }
        for d in getattr(result._metrics, "decision_log", [])
    ]

    planning = []
    if result._metrics.production:
        for o in result._metrics.production.orders.values():
            times = sorted(p.completion_time for p in result._lifecycle()
                           if p.completion_time is not None and p.attributes.get("order") == o.name)
            planning.append([o.name + " shipped", [[0, 0]] + [[t, i+1] for i, t in enumerate(times)], f"/{o.quantity}"])
        for sku, location in result._metrics.production.bins:
            timeline = [[r["time"], r["available"]] for r in result._metrics.inventory if r["sku"] == sku and r["location"] == location]
            planning.append([sku + " available · " + location, timeline, ""])
    return {
        "planning": planning,
        "name": result.scenario_name,
        "width": float(plant.width),
        "height": float(plant.height),
        "duration": round(float(result.scheduled_duration), 3),
        "elapsed": round(float(result.elapsed_time), 3),
        "warm_up": round(float(result.warm_up), 3),
        "aisles": [
            [[round(a[0], 2), round(a[1], 2)], [round(b[0], 2), round(b[1], 2)]]
            for a, b in getattr(plant, "aisles", [])
        ],
        "stationary": stationary,
        "mobile": mobile,
        "edges": edges,
        "parts": parts_data,
        "wip_timeline": [[round(t, 3), int(v)] for t, v in result._metrics.wip.timeline],
        "completed_timeline": [[round(t, 3), int(v)] for t, v in result._metrics.completed_timeline],
        "scrap_timeline": [[round(t, 3), int(v)] for t, v in result._metrics.scrap_timeline],
        "machine_util": machine_util,
        "station": plant.operations.station,
        "bottleneck": result.likely_bottleneck,
        "stalls": len(result.stalls),
        "decisions": decisions,
        "summary": {
            "units_produced": result.units_produced,
            "throughput_scheduled": round(float(result.throughput_scheduled), 2),
            "average_lead_time": round(float(result.average_lead_time), 2),
            "average_wip": round(float(result.average_wip), 2),
            "units_scrapped": result.units_scrapped,
        },
    }


def export_html_viewer(
    result: Any,
    path: str | Path = "outputs/animations/viewer.html",
) -> Path:
    """Write a self-contained offline interactive 2D HTML5 Canvas viewer to ``path``."""
    html = render_viewer(result)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")
    return target


def render_viewer(result, *, embedded=False):
    if not result._metrics.record_traces:
        raise ValueError("Replay requires record_traces=True.")
    payload = build_viewer_payload(result)
    return _render_payload(payload, embedded)


def refresh_replay(path: Path) -> str:
    """Open a saved desktop replay with current styling and its original run data."""
    html = path.read_text(encoding="utf-8")
    marker = "\nconst DATA = "
    start = html.find(marker)
    if start < 0:
        return html
    try:
        payload, _ = json.JSONDecoder().raw_decode(html, start + len(marker))
    except ValueError:
        return html
    # Preserve older standalone formats that lack the current replay data.
    required = {"name", "stationary", "mobile", "parts", "summary", "completed_timeline", "aisles"}
    if not isinstance(payload, dict) or not required.issubset(payload):
        return html
    return _render_payload(payload, embedded=False)


def _render_payload(payload, embedded):
    payload["embedded"] = embedded
    json_blob = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    return (_HTML_TEMPLATE.replace("__LOGO__", "" if embedded else logo_html())
            .replace("__TITLE__", escape(payload["name"]))
            .replace("__SIM_DATA__", json_blob))


def view_result(
    result: Any,
    path: str | Path | None = None,
    *,
    open_browser: bool = True,
) -> Path:
    """Export the interactive HTML5 viewer and optionally launch it in the default browser."""
    if path is None:
        stem = "_".join(result.scenario_name.casefold().split()).replace("/", "-")
        path = Path(result.plant.output_dir) / "animations" / f"{stem}_viewer.html"
    out = export_html_viewer(result, path=path)
    if open_browser:
        webbrowser.open(out.resolve().as_uri())
    return out


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__ — Manufacturing Simulator v2.1 Viewer</title>
<style>
  :root {
    color-scheme: light dark;
    --bg: #f7f8f6;
    --surface: #ffffff;
    --surface-alt: #e8f4f3;
    --canvas-bg: #f7f8f6;
    --floor-bg: #ffffff;
    --grid-line: #edf1f1;
    --border: #dde3e6;
    --border-strong: #68727d;
    --text: #242a2f;
    --muted: #606c76;
    --accent: #147c82;
    --accent-text: #ffffff;
    --aisle-fill: #f3f4f6;
    --aisle-line: #9ca3af;
    --route-line: #68727d;
    --spaghetti-loaded: #147c82;
    --spaghetti-empty: #9ca3af;
    --part-fill: #b34038;
    --part-stroke: #ffffff;
    --worker-empty: #715195;
    --worker-loaded: #d97706;
    --equip-empty: #606c76;
    --equip-loaded: #059669;
    --badge-q-bg: #a75128;
    --badge-q-fg: #ffffff;

    --kind-Source-bg: #e8f4f3;     --kind-Source-bd: #147c82;
    --kind-Buffer-bg: #f8f1df;     --kind-Buffer-bd: #956719;
    --kind-Conveyor-bg: #edf1f1;   --kind-Conveyor-bd: #606c76;
    --kind-Sink-bg: #eaf0f6;       --kind-Sink-bd: #486783;
    --kind-Machine-bg: #e2f2f1;    --kind-Machine-bd: #345e90;
    --kind-Combiner-bg: #e0f2fe;   --kind-Combiner-bd: #0369a1;
    --kind-Separator-bg: #e0e7ff;  --kind-Separator-bd: #4338ca;

    --st-PROCESSING-bg: #def2e8;         --st-PROCESSING-bd: #486783;
    --st-SETUP-bg: #e4edf8;              --st-SETUP-bd: #345e90;
    --st-DOWN-bg: #fbe7e5;               --st-DOWN-bd: #b34038;
    --st-OFF_SHIFT-bg: #edf1f1;          --st-OFF_SHIFT-bd: #606c76;
    --st-BLOCKED-bg: #fce9da;            --st-BLOCKED-bd: #a54d24;
    --st-WAITING_FOR_WORKER-bg: #efe8f7; --st-WAITING_FOR_WORKER-bd: #715195;
    --st-STARVED-bg: #faf3d5;            --st-STARVED-bd: #866510;
    --st-IDLE-bg: #f3f4f6;               --st-IDLE-bd: #68727d;
  }

  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --bg: #141619;
      --surface: #1c1f24;
      --surface-alt: #24282f;
      --canvas-bg: #111316;
      --floor-bg: #1a1d22;
      --grid-line: #272b33;
      --border: #323842;
      --border-strong: #8b949e;
      --text: #f3f4f6;
      --muted: #9ca3af;
      --accent: #67cec6;
      --accent-text: #102625;
      --aisle-fill: #22262d;
      --aisle-line: #4b5563;
      --route-line: #6b7280;
      --spaghetti-loaded: #67cec6;
      --spaghetti-empty: #4b5563;
      --part-fill: #f87171;
      --part-stroke: #141619;
      --worker-empty: #a78bfa;
      --worker-loaded: #f59e0b;
      --equip-empty: #9ca3af;
      --equip-loaded: #34d399;
      --badge-q-bg: #ea580c;
      --badge-q-fg: #ffffff;

      --kind-Source-bg: #13382e;     --kind-Source-bd: #34d399;
      --kind-Buffer-bg: #3d2c12;     --kind-Buffer-bd: #f59e0b;
      --kind-Conveyor-bg: #272b33;   --kind-Conveyor-bd: #9ca3af;
      --kind-Sink-bg: #163621;       --kind-Sink-bd: #4ade80;
      --kind-Machine-bg: #172b45;    --kind-Machine-bd: #60a5fa;
      --kind-Combiner-bg: #163042;   --kind-Combiner-bd: #38bdf8;
      --kind-Separator-bg: #21244a;  --kind-Separator-bd: #818cf8;

      --st-PROCESSING-bg: #143d24;         --st-PROCESSING-bd: #22c55e;
      --st-SETUP-bg: #172e52;              --st-SETUP-bd: #3b82f6;
      --st-DOWN-bg: #4a1919;               --st-DOWN-bd: #ef4444;
      --st-OFF_SHIFT-bg: #252930;          --st-OFF_SHIFT-bd: #6b7280;
      --st-BLOCKED-bg: #4a2511;            --st-BLOCKED-bd: #f97316;
      --st-WAITING_FOR_WORKER-bg: #301d52; --st-WAITING_FOR_WORKER-bd: #a855f7;
      --st-STARVED-bg: #423610;            --st-STARVED-bd: #eab308;
      --st-IDLE-bg: #22262c;               --st-IDLE-bd: #6b7280;
    }
  }

  :root[data-theme="dark"] {
    --bg: #141619;
    --surface: #1c1f24;
    --surface-alt: #24282f;
    --canvas-bg: #111316;
    --floor-bg: #1a1d22;
    --grid-line: #272b33;
    --border: #323842;
    --border-strong: #8b949e;
    --text: #f3f4f6;
    --muted: #9ca3af;
    --accent: #67cec6;
    --accent-text: #102625;
    --aisle-fill: #22262d;
    --aisle-line: #4b5563;
    --route-line: #6b7280;
    --spaghetti-loaded: #67cec6;
    --spaghetti-empty: #4b5563;
    --part-fill: #f87171;
    --part-stroke: #141619;
    --worker-empty: #a78bfa;
    --worker-loaded: #f59e0b;
    --equip-empty: #9ca3af;
    --equip-loaded: #34d399;
    --badge-q-bg: #ea580c;
    --badge-q-fg: #ffffff;

    --kind-Source-bg: #13382e;     --kind-Source-bd: #34d399;
    --kind-Buffer-bg: #3d2c12;     --kind-Buffer-bd: #f59e0b;
    --kind-Conveyor-bg: #272b33;   --kind-Conveyor-bd: #9ca3af;
    --kind-Sink-bg: #163621;       --kind-Sink-bd: #4ade80;
    --kind-Machine-bg: #172b45;    --kind-Machine-bd: #60a5fa;
    --kind-Combiner-bg: #163042;   --kind-Combiner-bd: #38bdf8;
    --kind-Separator-bg: #21244a;  --kind-Separator-bd: #818cf8;

    --st-PROCESSING-bg: #143d24;         --st-PROCESSING-bd: #22c55e;
    --st-SETUP-bg: #172e52;              --st-SETUP-bd: #3b82f6;
    --st-DOWN-bg: #4a1919;               --st-DOWN-bd: #ef4444;
    --st-OFF_SHIFT-bg: #252930;          --st-OFF_SHIFT-bd: #6b7280;
    --st-BLOCKED-bg: #4a2511;            --st-BLOCKED-bd: #f97316;
    --st-WAITING_FOR_WORKER-bg: #301d52; --st-WAITING_FOR_WORKER-bd: #a855f7;
    --st-STARVED-bg: #423610;            --st-STARVED-bd: #eab308;
    --st-IDLE-bg: #22262c;               --st-IDLE-bd: #6b7280;
  }

  * { box-sizing: border-box; }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font: 14px/1.45 "Noto Sans", "Helvetica Neue", Helvetica, Arial, sans-serif;
    background: var(--bg);
    color: var(--text);
    height: 100vh;
    height: 100dvh;
    display: flex;
    flex-direction: column;
    accent-color: var(--accent);
  }
  header, .ctrl, .playback { display: flex; align-items: center; gap: 8px; }
  header {
    padding: 8px 24px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    flex-wrap: wrap;
  }
  .identity { display:flex; align-items:center; gap:14px; min-width:0; margin-right:auto; }
  .logo { width:108px; height:auto; background:white; border-radius:6px; padding:3px; }
  h1 { font-size: 22px; line-height: 1.2; margin: 0; overflow-wrap: anywhere; }
  .ctrl { flex-wrap: wrap; }
  button, select {
    background: var(--surface);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 7px 11px;
    font: inherit;
    font-size: 13px;
    cursor: pointer;
  }
  button.active { background: var(--surface-alt); color: var(--accent); border-color: currentColor; }
  button:hover, select:hover { border-color: var(--accent); }
  :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  main { flex: 1; display: flex; min-height: 0; }
  .viewer { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  #stage { flex: 1; min-height: 0; overflow: hidden; background: var(--canvas-bg); }
  canvas { width: 100%; height: 100%; display: block; cursor: grab; }
  canvas:active { cursor: grabbing; }
  .playback {
    background: var(--surface);
    border-top: 1px solid var(--border);
    padding: 14px 24px;
    gap: 12px;
  }
  #btnPlay { min-width: 74px; background: var(--accent); color: var(--accent-text); border-color: var(--accent); font-weight: bold; }
  input[type=range] { flex: 1; min-width: 0; cursor: pointer; }
  .clock { font-variant-numeric: tabular-nums; min-width: 9ch; text-align: right; }
  aside {
    width: 318px;
    background: var(--surface);
    border-left: 1px solid var(--border);
    padding: 0 22px;
    overflow-y: auto;
    overflow-wrap: anywhere;
  }
  .card { padding: 18px 0; }
  .card + .card { border-top: 1px solid var(--border); }
  h2 { font-size: 16px; margin: 0 0 12px; }
  .kpi-grid, .legend { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .lbl, .kv span { color: var(--muted); }
  .lbl { font-size: 13px; }
  .val { font-size: 22px; font-weight: bold; font-variant-numeric: tabular-nums; }
  #kProd { color: var(--accent); }
  .bar-row + .bar-row { margin-top: 10px; }
  .bar-hdr { display: flex; justify-content: space-between; margin-bottom: 5px; font-size: 13px; }
  .bar-bg { height: 5px; background: var(--border); border-radius: 3px; overflow: hidden; }
  .bar-fg { height: 100%; background: var(--accent); }
  .legend { gap: 8px; font-size: 12px; }
  .leg-item { display: flex; align-items: center; gap: 7px; }
  .swatch { width: 11px; height: 11px; border-radius: 3px; border: 1px solid; flex-shrink: 0; }
  .kv { font-size: 13px; line-height: 1.6; }
  @media (max-width: 800px) {
    header, .playback { padding: 12px; }
    .logo { width:90px; }
    h1 { font-size: 18px; }
    .ctrl, .playback { gap: 6px; }
    button, select { padding: 6px; font-size: 12px; }
    main { display: block; overflow-y: auto; }
    .viewer { height: max(300px, 48dvh); }
    aside { width: auto; border: 0; border-top: 1px solid var(--border); }
  }
  @media (max-height: 480px) {
    main { display: block; overflow-y: auto; }
    .viewer { height: 300px; }
    aside { width: auto; }
  }
  summary { cursor: pointer; font-weight: bold; color: var(--accent); }
  details label { display: block; margin-top: 10px; font-size: 13px; }
  details select { display: block; margin-top: 4px; width: 100%; }
  #trends { height: 182px; margin-top: 12px; cursor: default; }
  #history { max-height: 115px; overflow: auto; white-space: pre-line; }
  #analysis small { display: block; margin: 6px 0; color: var(--muted); }
  #timeline { height: 24px; cursor: crosshair; }
  body.embedded :is(aside,.playback,.ctrl) { display:none; }
  body.embedded main { display:flex; }
  body.embedded .viewer { height:auto; }
  body.embedded header { padding:10px 14px; }
  body.embedded h1 { font-size:16px; }
  #brief { color:var(--accent); font-size:13px; }
</style>
</head>
<body>
<header>
  <div class="identity">__LOGO__<h1>__TITLE__</h1></div><span id="brief"></span>
  <div class="ctrl">
    <button id="btnResetView">Reset view</button>
    <button id="btnRoutes" class="active">Routes</button>
    <button id="btnSpaghetti">Spaghetti</button>
    <button id="btnDecisions" class="active">Decisions</button>
    <select id="selTheme" title="Color theme">
      <option value="system">Theme: System</option>
      <option value="light" selected>Theme: Light</option>
      <option value="dark">Theme: Dark</option>
    </select>
  </div>
</header>
<main>
  <div class="viewer">
    <div id="stage"><canvas id="cv"></canvas></div>
    <div class="playback">
      <button id="btnPlay" class="active">Pause</button>
      <button id="next" title="Pause and step to next event">Next</button>
      <select id="selSpeed" title="Playback speed">
        <option value="0.5">0.5x</option>
        <option value="1">1x</option>
        <option value="5">5x</option>
        <option value="20" selected>20x</option>
        <option value="50">50x</option>
        <option value="100">100x</option>
        <option value="200">200x</option>
      </select>
      <input id="rngTime" aria-label="Simulation time" type="range" min="0" max="1000" value="0">
      <div id="txtClock" class="clock">0.0 s</div>
    </div>
  </div>
  <aside>
    <div class="card">
      <h2>Production</h2>
      <div class="kpi-grid">
        <div class="kpi"><div class="lbl">Produced</div><div id="kProd" class="val">0</div></div>
        <div class="kpi"><div class="lbl">Work in progress</div><div id="kWip" class="val">0</div></div>
        <div class="kpi"><div class="lbl">Scrapped</div><div id="kScrap" class="val">0</div></div>
        <div class="kpi"><div class="lbl">Run avg. lead (s)</div><div id="kLead" class="val">0</div></div>
      </div>
    </div>
    <div class="card">
      <details id="planning" hidden><summary>Orders and stock</summary>
        <div id="balances" style="white-space:pre-line"></div></details>
      <details id="analysis">
        <summary>Explore run</summary>
        <label>Product routes and parts<select id="product"><option value="">All products</option></select></label>
        <label>Track a part<select id="part"><option value="">None</option></select></label>
        <div id="history" class="kv"></div>
        <label><input type="checkbox" id="heat"> Traffic heatmap · full run</label>
        <small>Darker cells indicate more vehicle travel.</small>
        <label><input type="checkbox" id="constraint"> Likely bottleneck</label>
        <small id="candidate"></small>
        <label>Machine<select id="machine"></select></label>
        <canvas id="trends" aria-label="Live production, WIP and queue charts"></canvas>
        <small>Machine states · click to seek</small>
        <canvas id="timeline" aria-label="Machine state history"></canvas>
        <small id="moment"></small>
      </details>
    </div>
    <div class="card">
      <h2>Machine states</h2>
      <div class="legend" id="stateLegend"></div>
    </div>
    <div class="card">
      <h2>Entities</h2>
      <div class="legend" id="entityLegend"></div>
    </div>
    <div class="card">
      <h2>Machine utilization · full run</h2>
      <div id="utilBars"></div>
    </div>
    <div class="card">
      <h2>Inspector</h2>
      <div id="inspector" class="kv"><span>Click any machine, buffer, or vehicle on the floorplan to inspect live state.</span></div>
    </div>
  </aside>
</main>
<script>
const DATA = __SIM_DATA__;
const STATES = ["PROCESSING", "SETUP", "DOWN", "OFF_SHIFT", "BLOCKED", "WAITING_FOR_WORKER", "STARVED", "IDLE"];

const cv = document.getElementById("cv");
const ctx = cv.getContext("2d");
const rng = document.getElementById("rngTime");
const txtClock = document.getElementById("txtClock");
const btnPlay = document.getElementById("btnPlay");
const selSpeed = document.getElementById("selSpeed");
const selTheme = document.getElementById("selTheme");

const byId = id => document.getElementById(id);
const safe = value => { const e=document.createElement("span"); e.textContent=value; return e.innerHTML; };
document.body.classList.toggle("embedded", DATA.embedded);
let playing = !DATA.embedded;
let simTime = DATA.warm_up;
let speed = parseFloat(selSpeed.value);
let showRoutes = true, showSpaghetti = false, showDecisions = true;
let selectedName = null;
let cam = { scale: 6, ox: 40, oy: 40 };
let dragging = false, dragStart = null;
let T = {};

function readTheme() {
  const cs = getComputedStyle(document.documentElement);
  const g = (v) => cs.getPropertyValue(v).trim();
  T = {
    canvasBg: g("--canvas-bg"),
    floorBg: g("--floor-bg"),
    gridLine: g("--grid-line"),
    border: g("--border"),
    borderStrong: g("--border-strong"),
    text: g("--text"),
    muted: g("--muted"),
    accent: g("--accent"),
    aisleFill: g("--aisle-fill"),
    aisleLine: g("--aisle-line"),
    routeLine: g("--route-line"),
    spagLoaded: g("--spaghetti-loaded"),
    spagEmpty: g("--spaghetti-empty"),
    partFill: g("--part-fill"),
    partStroke: g("--part-stroke"),
    workerEmpty: g("--worker-empty"),
    workerLoaded: g("--worker-loaded"),
    equipEmpty: g("--equip-empty"),
    equipLoaded: g("--equip-loaded"),
    badgeQBg: g("--badge-q-bg"),
    badgeQFg: g("--badge-q-fg"),
    states: {},
    kinds: {},
  };
  for (const s of STATES) {
    T.states[s] = { bg: g(`--st-${s}-bg`), bd: g(`--st-${s}-bd`) };
  }
  for (const k of ["Source", "Buffer", "Conveyor", "Sink", "Machine", "Combiner", "Separator"]) {
    T.kinds[k] = { bg: g(`--kind-${k}-bg`), bd: g(`--kind-${k}-bd`) };
  }
  renderLegends();
}

function stateLabel(state) {
  return state[0] + state.slice(1).toLowerCase().replace(/_/g, " ");
}

function renderLegends() {
  const legEl = document.getElementById("stateLegend");
  legEl.innerHTML = "";
  for (const s of STATES) {
    const div = document.createElement("div");
    div.className = "leg-item";
    div.innerHTML = `<span class="swatch" style="background:${T.states[s].bg};border-color:${T.states[s].bd}"></span>${stateLabel(s)}`;
    legEl.appendChild(div);
  }
  const entEl = document.getElementById("entityLegend");
  entEl.innerHTML = "";
  const ents = [
    ["WIP Part", T.partFill, T.partFill],
    ["Vehicle Loaded", T.equipLoaded, T.equipLoaded],
    ["Vehicle Empty", T.equipEmpty, T.equipEmpty],
    ["Worker Loaded", T.workerLoaded, T.workerLoaded],
    ["Worker Empty", T.workerEmpty, T.workerEmpty],
  ];
  for (const [label, bg, bd] of ents) {
    const div = document.createElement("div");
    div.className = "leg-item";
    div.innerHTML = `<span class="swatch" style="background:${bg};border-color:${bd}"></span>${label}`;
    entEl.appendChild(div);
  }
}

document.getElementById("kLead").textContent = DATA.summary.average_lead_time.toFixed(1);
const utilEl = document.getElementById("utilBars");
for (const [name, pct] of Object.entries(DATA.machine_util)) {
  const row = document.createElement("div");
  row.className = "bar-row";
  row.innerHTML = `<div class="bar-hdr"><span>${safe(name)}</span><span>${pct.toFixed(1)}%</span></div>
    <div class="bar-bg"><div class="bar-fg" style="width:${Math.min(100, pct)}%"></div></div>`;
  utilEl.appendChild(row);
}

function resize() {
  const rect = cv.parentElement.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  cv.width = rect.width * dpr;
  cv.height = rect.height * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  resetCamera();
}

function resetCamera() {
  const rect = cv.parentElement.getBoundingClientRect();
  const pad = Math.min(46, rect.width * 0.08);
  const sx = (rect.width - pad * 2) / Math.max(1, DATA.width);
  const sy = (rect.height - pad * 2) / Math.max(1, DATA.height);
  cam.scale = Math.max(0.5, Math.min(sx, sy));
  cam.ox = (rect.width - DATA.width * cam.scale) / 2;
  cam.oy = (rect.height - DATA.height * cam.scale) / 2;
}

function worldToScreen(x, y) {
  return [cam.ox + x * cam.scale, cam.oy + (DATA.height - y) * cam.scale];
}
function screenToWorld(sx, sy) {
  return [(sx - cam.ox) / cam.scale, DATA.height - (sy - cam.oy) / cam.scale];
}

function valueAt(tl, t) {
  if (!tl || !tl.length) return 0;
  let lo = 0, hi = tl.length - 1, ans = tl[0][1];
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (tl[mid][0] <= t) { ans = tl[mid][1]; lo = mid + 1; } else hi = mid - 1;
  }
  return ans;
}

function polyPos(wps, frac) {
  if (wps.length === 1) return [wps[0][0], wps[0][1], 0];
  let total = 0;
  const lens = [];
  for (let i = 0; i < wps.length - 1; i++) {
    const l = Math.hypot(wps[i+1][0] - wps[i][0], wps[i+1][1] - wps[i][1]);
    lens.push(l); total += l;
  }
  if (total <= 1e-9) return [wps[0][0], wps[0][1], 0];
  let target = Math.max(0, Math.min(1, frac)) * total;
  for (let i = 0; i < lens.length; i++) {
    if (target <= lens[i] || i === lens.length - 1) {
      const f = lens[i] > 0 ? target / lens[i] : 1;
      const x = wps[i][0] + (wps[i+1][0] - wps[i][0]) * f;
      const y = wps[i][1] + (wps[i+1][1] - wps[i][1]) * f;
      const ang = Math.atan2(-(wps[i+1][1] - wps[i][1]), wps[i+1][0] - wps[i][0]);
      return [x, y, ang];
    }
    target -= lens[i];
  }
  return [wps[wps.length-1][0], wps[wps.length-1][1], 0];
}

function mobileStateAt(m, t) {
  let x = m.cx, y = m.cy, ang = 0, loaded = false, combined = false;
  for (const seg of m.segs) {
    if (t >= seg.e) {
      const last = seg.wps[seg.wps.length - 1];
      x = last[0]; y = last[1];
    } else if (t >= seg.s && t < seg.e) {
      const frac = seg.e > seg.s ? (t - seg.s) / (seg.e - seg.s) : 1;
      [x, y, ang] = polyPos(seg.wps, frac);
      loaded = seg.loaded; combined = seg.combined;
      break;
    } else break;
  }
  return { x, y, ang, loaded, combined };
}

function dockAt(st) {
  // Recorded waypoints are rounded to hundredths of a foot on each axis.
  return DATA.stationary.find(c => Math.hypot(c.cx-st.x, c.cy-st.y) <= 0.008);
}

function partPosAt(p, t) {
  let x = p.x0, y = p.y0, moving = false;
  for (const mv of p.moves) {
    const [s, e, x1, y1, x2, y2] = mv;
    if (t >= e) { x = x2; y = y2; }
    else if (t >= s && t < e) {
      const f = e > s ? (t - s) / (e - s) : 1;
      if (mv[6]) return [...polyPos(mv[6], f).slice(0,2), true];
      return [x1 + (x2 - x1) * f, y1 + (y2 - y1) * f, true];
    } else break;
  }
  return [x, y, moving];
}

function drawArrow(x1, y1, x2, y2) {
  const ang = Math.atan2(y2 - y1, x2 - x1);
  const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
  ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
  const hl = 6;
  ctx.beginPath();
  ctx.moveTo(mx + hl * Math.cos(ang), my + hl * Math.sin(ang));
  ctx.lineTo(mx - hl * Math.cos(ang - 0.55), my - hl * Math.sin(ang - 0.55));
  ctx.lineTo(mx - hl * Math.cos(ang + 0.55), my - hl * Math.sin(ang + 0.55));
  ctx.closePath();
  ctx.fill();
}

const span = Math.max(0.001, DATA.elapsed - DATA.warm_up);
const machines = DATA.stationary.filter(c => c.state_timeline);
const product = byId("product"), parts = byId("part"), machine = byId("machine");
let tracked = null, heatCells = null, events = null;
for (const name of new Set([...DATA.edges.map(e=>e.product), ...DATA.parts.map(p=>p.product)]))
  product.add(new Option(name,name));
for (const m of machines) machine.add(new Option(m.profile ? m.name+" · "+m.profile : m.name,m.name));
if (!machines.length) {
  machine.add(new Option("No machines",""));
  byId("timeline").hidden = true;
}
byId("candidate").textContent = DATA.bottleneck ?
  DATA.bottleneck+" · based on full-run utilization and queues" : "No machine data";
if (DATA.stalls) byId("brief").textContent = DATA.stalls+" unfinished at end";

function listParts() {
  parts.length = 1;
  tracked = null;
  byId("history").textContent = "";
  for (const p of DATA.parts) {
    if (!product.value || product.value === p.product)
      parts.add(new Option(p.id+" · "+p.product,p.id));
  }
}
product.onchange = listParts;
byId("analysis").ontoggle = () => {
  if (byId("analysis").open && parts.length === 1) listParts();
};
parts.onchange = () => {
  tracked = DATA.parts.find(p=>p.id===parts.value);
  if (tracked) seekReplay(tracked.t0);
  byId("history").textContent = tracked ? (tracked.lineage ? tracked.lineage+"\n" : "") + tracked.events.map(
    ([t,kind,where])=>t+" s · "+kind.replaceAll("_"," ")+" "+where).join("\n") : "";
};
function seekReplay(t) {
  playing = false;
  btnPlay.textContent = "Play";
  btnPlay.classList.remove("active");
  simTime = Math.min(DATA.elapsed, Math.max(DATA.warm_up,t));
  draw();
}
byId("next").onclick = () => {
  if (!events) {
    const times = new Set([DATA.elapsed]);
    for (const p of DATA.parts) for (const [t] of p.events) times.add(t);
    for (const m of machines) for (const [t] of m.state_timeline) times.add(t);
    for (const m of DATA.mobile) for (const seg of m.segs) { times.add(seg.s); times.add(seg.e); }
    for (const d of DATA.decisions) times.add(d.t);
    events = [...times].sort((a,b)=>a-b);
  }
  seekReplay(events.find(t=>t>simTime) ?? DATA.warm_up);
};
byId("timeline").onclick = e => seekReplay(DATA.warm_up + span*e.offsetX/e.target.clientWidth);

function drawHeat() {
  const size = 5;
  if (!heatCells) {
    const cells = new Map();
    for (const m of DATA.mobile) {
      if (m.kind === "Worker") continue;
      for (const {wps} of m.segs) {
        for (let i=1; i<wps.length; i++) {
          const [x,y]=wps[i-1], dx=wps[i][0]-x, dy=wps[i][1]-y;
          const distance=Math.hypot(dx,dy), n=Math.ceil(distance);
          for (let j=0;j<n;j++) {
            const u=(j+0.5)/n;
            const a=Math.floor((x+dx*u)/size)*size, b=Math.floor((y+dy*u)/size)*size;
            const key=a+","+b;
            if (!cells.has(key)) cells.set(key,{a,b,weight:0});
            cells.get(key).weight+=distance/n;
          }
        }
      }
    }
    heatCells=[...cells.values()];
    const peak=heatCells.reduce((v,c)=>Math.max(v,c.weight),1);
    for (const c of heatCells) c.weight=Math.sqrt(c.weight/peak);
  }
  ctx.save();
  ctx.fillStyle=T.partFill;
  for (const {a,b,weight} of heatCells) {
    ctx.globalAlpha=weight*0.65;
    ctx.fillRect(...worldToScreen(a,b),size*cam.scale,-size*cam.scale);
  }
  ctx.restore();
}

function plotContext(id) {
  const el=byId(id), ratio=window.devicePixelRatio||1;
  const w=el.clientWidth, h=el.clientHeight;
  if (el.width!==Math.round(w*ratio) || el.height!==Math.round(h*ratio)) {
    el.width=Math.round(w*ratio); el.height=Math.round(h*ratio);
  }
  const g=el.getContext("2d");
  g.setTransform(ratio,0,0,ratio,0,0);
  g.clearRect(0,0,w,h);
  return [g,w,h];
}
function drawAnalysis() {
  const m=machines[machine.selectedIndex];
  const [g,w]=plotContext("trends");
  const stop=(simTime-DATA.warm_up)/span*w;
  g.font="12px sans-serif";
  const rows=[
    ["Throughput / h", t=>t>DATA.warm_up ? valueAt(DATA.completed_timeline,t)*3600/(t-DATA.warm_up) : 0],
    ["WIP",t=>valueAt(DATA.wip_timeline,t)]
  ];
  if(m) rows.push(["Queue", t=>valueAt(m.queue_timeline,t)]);
  rows.forEach(([label,read],i)=>{
    const y=i*60, samples=[];
    for(let x=0;x<stop;x+=2) samples.push([x,read(DATA.warm_up+span*x/w)]);
    samples.push([stop,read(simTime)]);
    const peak=Math.max(1,...samples.map(s=>s[1]));
    g.fillStyle=T.text;
    g.fillText(label+" · "+read(simTime).toFixed(i?0:1),0,y+13);
    g.fillStyle=T.gridLine; g.fillRect(0,y+51,w,1);
    g.strokeStyle=T.accent; g.lineWidth=1.6; g.beginPath();
    for(const [x,v] of samples) g.lineTo(x,y+51-v*31/peak);
    g.stroke();
  });
  if(!m) return;
  const [bar,width,h]=plotContext("timeline");
  const tl=m.state_timeline;
  const px=t=>(t-DATA.warm_up)/span*width;
  tl.forEach(([t,state],i)=>{
    bar.fillStyle=T.states[state].bd;
    bar.fillRect(px(t),3,px(tl[i+1]?.[0]??DATA.elapsed)-px(t),h-6);
  });
  bar.fillStyle=T.text; bar.fillRect(px(simTime)-1,0,2,h);
  byId("moment").textContent=stateLabel(valueAt(tl,simTime))+" · "+simTime.toFixed(1)+" s";
}

function draw() {
  const rect = cv.parentElement.getBoundingClientRect();
  ctx.fillStyle = T.canvasBg;
  ctx.fillRect(0, 0, rect.width, rect.height);

  // Floorplan slab & 10-ft grid
  const [bx, by] = worldToScreen(0, DATA.height);
  const bw = DATA.width * cam.scale, bh = DATA.height * cam.scale;
  ctx.fillStyle = T.floorBg;
  ctx.fillRect(bx, by, bw, bh);

  ctx.strokeStyle = T.gridLine;
  ctx.lineWidth = 1;
  ctx.fillStyle = T.muted;
  ctx.font = "500 10px sans-serif";
  for (let gx = 0; gx <= DATA.width; gx += 10) {
    const [sx] = worldToScreen(gx, 0);
    ctx.beginPath(); ctx.moveTo(sx, by); ctx.lineTo(sx, by + bh); ctx.stroke();
    if (gx % 20 === 0) {
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      ctx.fillText(`${gx}`, sx, by + bh + 5);
    }
  }
  for (let gy = 0; gy <= DATA.height; gy += 10) {
    const [, sy] = worldToScreen(0, gy);
    ctx.beginPath(); ctx.moveTo(bx, sy); ctx.lineTo(bx + bw, sy); ctx.stroke();
    if (gy % 20 === 0) {
      ctx.textAlign = "right"; ctx.textBaseline = "middle";
      ctx.fillText(`${gy}`, bx - 6, sy);
    }
  }
  ctx.strokeStyle = T.border;
  ctx.lineWidth = 1;
  ctx.strokeRect(bx, by, bw, bh);

  // Aisles (flat corridor lane + dashed centerline)
  if (DATA.aisles.length) {
    ctx.save();
    for (const [a, b] of DATA.aisles) {
      const [x1, y1] = worldToScreen(a[0], a[1]);
      const [x2, y2] = worldToScreen(b[0], b[1]);
      ctx.strokeStyle = T.aisleFill;
      ctx.lineWidth = Math.max(8, cam.scale * 3.5);
      ctx.lineCap = "butt";
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
      ctx.strokeStyle = T.aisleLine;
      ctx.lineWidth = 1.2;
      ctx.setLineDash([6, 4]);
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.restore();
  }

  // Directed product routes
  if (byId("heat").checked) drawHeat();
  if (showRoutes) {
    ctx.strokeStyle = T.routeLine;
    ctx.fillStyle = T.routeLine;
    ctx.lineWidth = 1.2;
    for (const edge of DATA.edges) {
      if (product.value && product.value !== edge.product) continue;
      const [x1, y1] = worldToScreen(edge.from[0], edge.from[1]);
      const [x2, y2] = worldToScreen(edge.to[0], edge.to[1]);
      drawArrow(x1, y1, x2, y2);
    }
  }

  // Spaghetti overlay (flat solid lines)
  if (showSpaghetti) {
    for (const m of DATA.mobile) {
      for (const seg of m.segs) {
        if (seg.s > simTime) break;
        ctx.strokeStyle = seg.loaded ? T.spagLoaded : T.spagEmpty;
        ctx.lineWidth = seg.loaded ? 1.5 : 1;
        ctx.beginPath();
        seg.wps.forEach((wp, idx) => {
          const [sx, sy] = worldToScreen(wp[0], wp[1]);
          if (idx === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
        });
        ctx.stroke();
      }
    }
  }

  if (DATA.station) {
    const [x,y] = worldToScreen(...DATA.station);
    ctx.fillStyle=T.accent;
    ctx.font="600 11px sans-serif";
    ctx.textAlign="center";
    ctx.fillText("Charger", x, y-8);
    ctx.fillRect(x-4,y-4,8,8);
  }
  // Stationary components (flat plain fills + crisp borders)
  for (const c of DATA.stationary) {
    const [sx, sy] = worldToScreen(c.x, c.y + c.h);
    const sw = c.w * cam.scale, sh = c.h * cam.scale;
    const style = c.state_timeline
      ? (T.states[valueAt(c.state_timeline, simTime)] || T.kinds.Machine)
      : (T.kinds[c.kind] || (c.kind === "ASRS" ? T.kinds.Buffer : T.kinds.Conveyor));
    const state = c.state_timeline ? valueAt(c.state_timeline, simTime) : null;

    ctx.fillStyle = style.bg;
    ctx.strokeStyle = (selectedName === c.name) ? T.text : style.bd;
    ctx.lineWidth = 1.5;
    ctx.fillRect(sx, sy, sw, sh);
    ctx.strokeRect(sx, sy, sw, sh);

    if (byId("constraint").checked && c.name === DATA.bottleneck) {
      ctx.strokeStyle = T.partFill;
      ctx.lineWidth = 3;
      ctx.strokeRect(sx-5, sy-5, sw+10, sh+10);
    }
    // Label
    ctx.fillStyle = T.text;
    ctx.font = `600 ${Math.max(10, Math.min(14, cam.scale * 1.8))}px sans-serif`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(c.name, sx + sw / 2, sy + sh / 2 - (state ? 6 : (c.occ_timeline ? 6 : 0)));

    if (state) {
      ctx.fillStyle = style.bd;
      ctx.font = `700 ${Math.max(9, Math.min(12, cam.scale * 1.5))}px sans-serif`;
      const phase = c.phases?.map(t => valueAt(t,simTime)).find(Boolean);
      const label = phase && ["SETUP","PROCESSING"].includes(state) ? phase : stateLabel(state);
      ctx.fillText(label, sx + sw / 2, sy + sh / 2 + 8, Math.max(1,sw-6));
      const q = valueAt(c.queue_timeline, simTime);
      if (q > 0) {
        const bwq = 28, bhq = 16;
        ctx.fillStyle = T.badgeQBg;
        ctx.fillRect(sx + sw - bwq, sy - bhq - 2, bwq, bhq);
        ctx.fillStyle = T.badgeQFg;
        ctx.font = "700 10px sans-serif";
        ctx.fillText(`Q:${q}`, sx + sw - bwq / 2, sy - bhq / 2 - 2);
      }
    }

    if (c.occ_timeline) {
      const occ = valueAt(c.occ_timeline, simTime);
      const cap = c.capacity || Math.max(1, occ);
      const ratio = Math.min(1, occ / cap);
      const barY = sy + sh - 8;
      ctx.fillStyle = T.border;
      ctx.fillRect(sx + 4, barY, sw - 8, 4);
      ctx.fillStyle = style.bd;
      ctx.fillRect(sx + 4, barY, (sw - 8) * ratio, 4);
      ctx.fillStyle = T.text;
      ctx.font = "600 10px sans-serif";
      ctx.fillText(`${occ} / ${c.capacity ?? "∞"}`, sx + sw / 2, sy + sh / 2 + 8);
    }
  }

  // Active WIP Parts (grid-offset stacked stationary parts so count is visible)
  const stationCounts = {};
  const partR = Math.max(3, Math.min(5, cam.scale * 0.42));
  for (const p of DATA.parts) {
    if (product.value && product.value !== p.product) continue;
    if (simTime >= p.t0 && simTime < p.t1) {
      let [wx, wy, moving] = partPosAt(p, simTime);
      let [sx, sy] = worldToScreen(wx, wy);
      if (!moving) {
        const key = `${Math.round(wx)},${Math.round(wy)}`;
        const idx = stationCounts[key] || 0;
        stationCounts[key] = idx + 1;
        const col = idx % 4, row = Math.floor(idx / 4);
        sx += (col - 1.5) * (partR * 2.1);
        sy += 22 + row * (partR * 2.1);
      }
      if (tracked === p) {
        ctx.strokeStyle = T.accent; ctx.lineWidth = 3;
        ctx.beginPath(); ctx.arc(sx,sy,partR+5,0,2*Math.PI); ctx.stroke();
      }
      ctx.fillStyle = T.partFill;
      ctx.strokeStyle = T.partStroke;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(sx, sy, partR, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
  }

  // Mobile resources (flat crisp shapes with directional nose)
  for (const m of DATA.mobile) {
    const st = mobileStateAt(m, simTime);
    if (m.kind === "Worker" && st.combined) continue;
    let [sx, sy] = worldToScreen(st.x, st.y);
    // Docked resources appear above the footprint to keep state and part labels legible.
    const dock = dockAt(st);
    if (dock) sy -= dock.h*cam.scale/2 + 15;
    const r = Math.max(5.5, Math.min(10, cam.scale * 0.85));
    const fill = m.kind === "Worker"
      ? (st.loaded ? T.workerLoaded : T.workerEmpty)
      : (st.loaded ? T.equipLoaded : T.equipEmpty);

    ctx.save();
    ctx.translate(sx, sy);
    ctx.rotate(st.ang);
    ctx.fillStyle = fill;
    ctx.strokeStyle = (selectedName === m.name) ? T.text : T.floorBg;
    ctx.lineWidth = (selectedName === m.name) ? 2.5 : 1.5;
    ctx.beginPath();
    if (m.kind === "Worker") {
      ctx.arc(0, 0, r * 0.78, 0, Math.PI * 2);
    } else {
      ctx.rect(-r, -r * 0.65, r * 2, r * 1.3);
    }
    ctx.fill();
    ctx.stroke();
    // Directional nose tick for vehicles
    if (m.kind !== "Worker") {
      ctx.fillStyle = T.floorBg;
      ctx.fillRect(r - 3, -2, 3, 4);
    }
    ctx.restore();

    ctx.fillStyle = T.text;
    ctx.font = "600 10px sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "bottom";
    ctx.fillText(m.name, sx, sy - r - 3);
  }

  // Policy decision callout
  if (showDecisions && DATA.decisions.length) {
    for (const d of DATA.decisions) {
      if (Math.abs(d.t - simTime) < Math.max(2, DATA.elapsed * 0.01)) {
        ctx.fillStyle = T.accent;
        ctx.fillRect(bx + 8, by + 8, 195, 20);
        ctx.fillStyle = "#ffffff";
        ctx.font = "600 10px sans-serif";
        ctx.textAlign = "left"; ctx.textBaseline = "middle";
        ctx.fillText(`Policy @ ${d.t}s: ${d.type}`, bx + 14, by + 18);
        break;
      }
    }
  }

  // Bottom-left scale bar (20 ft)
  const scalePx = 20 * cam.scale;
  const sbX = 16, sbY = rect.height - 18;
  ctx.strokeStyle = T.borderStrong; ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(sbX, sbY - 4); ctx.lineTo(sbX, sbY);
  ctx.lineTo(sbX + scalePx, sbY); ctx.lineTo(sbX + scalePx, sbY - 4);
  ctx.stroke();
  ctx.fillStyle = T.muted; ctx.font = "600 10px sans-serif";
  ctx.textAlign = "left"; ctx.textBaseline = "bottom";
  ctx.fillText("20 ft", sbX, sbY - 5);

  if (DATA.planning?.length) {
    byId("planning").hidden = false;
    if (byId("planning").open) byId("balances").textContent = DATA.planning.map(
      ([label, timeline, suffix])=>label+" · "+valueAt(timeline,simTime)+suffix).join("\n");
  }
  // Sync live KPIs
  document.getElementById("kProd").textContent = valueAt(DATA.completed_timeline, simTime);
  document.getElementById("kWip").textContent = valueAt(DATA.wip_timeline, simTime);
  document.getElementById("kScrap").textContent = valueAt(DATA.scrap_timeline, simTime);
  txtClock.textContent = `${simTime.toFixed(1)} s`;
  rng.value = (simTime-DATA.warm_up)/span*1000;
  if (DATA.embedded) byId("brief").textContent = txtClock.textContent + " · " +
      byId("kProd").textContent + " produced · " + byId("kWip").textContent + " WIP";
  if (byId("analysis").open) drawAnalysis();
  updateInspector();
}

function updateInspector() {
  if (!selectedName) {
    if (byId("inspector").dataset.active) {
      byId("inspector").textContent = "Select a station or vehicle.";
      delete byId("inspector").dataset.active;
    }
    return;
  }
  byId("inspector").dataset.active = "1";
  const el = document.getElementById("inspector");
  const st = DATA.stationary.find(c => c.name === selectedName);
  if (st) {
    let html = `<div><span>Name:</span> ${safe(st.name)} (${st.kind})</div>`
      + `<div><span>Position:</span> (${st.x.toFixed(1)}, ${st.y.toFixed(1)}) ft</div>`
      + `<div><span>Footprint:</span> ${st.w} × ${st.h} ft</div>`;
    if (st.state_timeline) {
      html += `<div><span>State:</span> ${valueAt(st.state_timeline, simTime)}</div>`
        + `<div><span>Queue:</span> ${valueAt(st.queue_timeline, simTime)}</div>`;
    }
    if (st.occ_timeline) {
      html += `<div><span>Occupancy:</span> ${valueAt(st.occ_timeline, simTime)} / ${st.capacity ?? "∞"}</div>`;
    }
    el.innerHTML = html;
    return;
  }
  const mb = DATA.mobile.find(m => m.name === selectedName);
  if (mb) {
    const cur = mobileStateAt(mb, simTime);
    el.innerHTML = `<div><span>Name:</span> ${safe(mb.name)} (${mb.kind})</div>`
      + `<div><span>Position:</span> (${cur.x.toFixed(1)}, ${cur.y.toFixed(1)}) ft</div>`
      + `<div><span>Speed:</span> ${mb.speed} ft/s</div>`
      + `<div><span>Status:</span> ${cur.loaded ? "Loaded" : "Empty / Idle"}</div>`;
  }
}

let lastFrame = performance.now();
function loop(now) {
  const dt = (now - lastFrame) / 1000;
  lastFrame = now;
  if (playing && DATA.elapsed > 0) {
    simTime += dt * speed;
    if (simTime > DATA.elapsed) simTime = DATA.warm_up;
  }
  draw();
  requestAnimationFrame(loop);
}

// Controls
btnPlay.onclick = () => { playing = !playing; btnPlay.textContent = playing ? "Pause" : "Play"; btnPlay.classList.toggle("active", playing); };
selSpeed.onchange = () => { speed = parseFloat(selSpeed.value); };
rng.oninput = () => seekReplay(DATA.warm_up + rng.value / 1000 * span);
document.getElementById("btnResetView").onclick = () => { resetCamera(); draw(); };
document.getElementById("btnRoutes").onclick = (e) => { showRoutes = !showRoutes; e.target.classList.toggle("active", showRoutes); };
document.getElementById("btnSpaghetti").onclick = (e) => { showSpaghetti = !showSpaghetti; e.target.classList.toggle("active", showSpaghetti); };
document.getElementById("btnDecisions").onclick = (e) => { showDecisions = !showDecisions; e.target.classList.toggle("active", showDecisions); };
selTheme.onchange = () => {
  if (selTheme.value === "system") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", selTheme.value);
  readTheme();
  draw();
};
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { readTheme(); draw(); });

cv.addEventListener("wheel", (e) => {
  e.preventDefault();
  const rect = cv.getBoundingClientRect();
  const mx = e.clientX - rect.left, my = e.clientY - rect.top;
  const [wx, wy] = screenToWorld(mx, my);
  const factor = e.deltaY < 0 ? 1.12 : 0.89;
  cam.scale = Math.max(0.4, Math.min(80, cam.scale * factor));
  const [nx, ny] = worldToScreen(wx, wy);
  cam.ox += mx - nx; cam.oy += my - ny;
}, { passive: false });

cv.addEventListener("mousedown", (e) => { dragging = true; dragStart = { x: e.clientX, y: e.clientY, ox: cam.ox, oy: cam.oy, moved: false }; });
window.addEventListener("mousemove", (e) => {
  if (!dragging) return;
  const dx = e.clientX - dragStart.x, dy = e.clientY - dragStart.y;
  if (Math.hypot(dx, dy) > 4) dragStart.moved = true;
  cam.ox = dragStart.ox + dx; cam.oy = dragStart.oy + dy;
});
window.addEventListener("mouseup", (e) => {
  if (dragging && !dragStart.moved) {
    const rect = cv.getBoundingClientRect();
    const [wx, wy] = screenToWorld(e.clientX - rect.left, e.clientY - rect.top);
    selectedName = null;
    for (const c of DATA.stationary) {
      if (wx >= c.x && wx <= c.x + c.w && wy >= c.y && wy <= c.y + c.h) { selectedName = c.name; break; }
    }
    if (!selectedName) {
      for (const m of DATA.mobile) {
        const st = mobileStateAt(m, simTime);
        const dock = dockAt(st);
        const y = st.y + (dock ? dock.h/2 + 15/cam.scale : 0);
        if (Math.hypot(wx - st.x, wy - y) <= Math.max(3,10/cam.scale)) { selectedName = m.name; break; }
      }
    }
    updateInspector();
  }
  dragging = false;
});

window.addEventListener("resize", () => { resize(); draw(); });
readTheme();
resize();
draw();
if (!DATA.embedded) requestAnimationFrame(loop);
</script>
</body>
</html>
"""
