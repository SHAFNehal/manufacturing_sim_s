"""Offline scenario dashboards and print styles shared with the student report."""
from html import escape
from math import sqrt
from pathlib import Path
from statistics import mean, stdev

from ._branding import logo_html


def write_page(path, title, body):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    heading = escape(title)
    target.write_text(f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{heading}</title><style>
body{{background:#f7f8f6;color:#242a2f;font:15px/1.5 "Noto Sans","Helvetica Neue",Arial,sans-serif;
margin:32px auto;width:min(1350px,94%);accent-color:#147c82}}
header{{display:flex;align-items:center;gap:20px}}
h1{{font-size:26px;line-height:1.2;margin:0;overflow-wrap:anywhere}}
@media(max-width:540px){{header{{gap:12px}}.logo{{width:90px;height:auto}}h1{{font-size:21px}}}}
h2{{font-size:18px;margin:26px 0 10px}} .scroll{{overflow:auto}}
table{{border-collapse:collapse;background:white;width:100%;font-variant-numeric:tabular-nums}}
th,td{{text-align:right;padding:9px 14px;border-bottom:1px solid #dde3e6;white-space:nowrap}}
th:first-child,td:first-child{{text-align:left}} th{{background:#e8f4f3;color:#0d5f66}}
section,nav{{display:flex;gap:14px;align-items:center;overflow:auto}}
nav{{padding:12px 0}} input{{flex:1;min-width:50px}}
button,select{{background:#147c82;color:white;border:none;border-radius:5px;padding:9px 13px}}
iframe{{border:1px solid #dde3e6;flex:1;min-width:min(430px,90%);height:350px}}
@media print{{body{{width:100%;font-size:9px}}th,td{{padding:3px}}.scroll{{overflow:visible}}}}
</style><body><header>{logo_html()}<h1>{heading}</h1></header>{body}</body></html>""", encoding="utf-8")
    return target


def export_comparison(scenarios, path="outputs/animations/comparison.html", *, metrics=None, costs=None):
    """Compare run, planning or economic metrics. Replays use the first run of each group."""
    from .results import ReplicationResult, ScenarioComparison, _t_critical_95
    from .viewer import render_viewer

    groups = [s.results if isinstance(s, ReplicationResult) else [s] for s in scenarios]
    if len(groups) < 2 or not all(groups):
        raise ValueError("Provide at least two nonempty scenarios.")
    runs = [g[0] for g in groups]
    start = max(r.warm_up for r in runs)
    end = max(r.elapsed_time for r in runs)
    if start >= min(r.elapsed_time for r in runs):
        raise ValueError("Replay windows do not overlap.")
    body = f"""<p>First run of each scenario · shorter runs stop at their final frame</p>
<nav><button id="play">Play</button><select aria-label="Speed" id="speed">
<option>1</option><option selected>20</option><option>100</option></select>×
<input aria-label="Simulation seconds" id="time" type="range" min="{start}" max="{end}"
value="{start}" step="any"><output id="clock"></output></nav><section>"""
    for r in runs:
        body += f'<iframe title="{escape(r.scenario_name)}" srcdoc="{escape(render_viewer(r, embedded=True))}"></iframe>'
    body += """</section><h2>Performance</h2>
<p>Means with 95% Student-t intervals for replicated runs. Δ is the difference from the first scenario.</p>
<div class="scroll"><table><tr><th>Metric</th>"""
    for g in groups:
        body += f"<th>{escape(g[0].scenario_name)} · n={len(g)}</th>"
    body += "</tr>"
    if costs is None or not isinstance(costs, (list, tuple)):
        costs = [costs] * len(groups)
    if len(costs) != len(groups):
        raise ValueError("Provide one cost model per scenario.")
    planning = {r: r.planning_metrics for g in groups for r in g} if metrics else {}
    planning_keys = {key for values in planning.values() for key in values}
    for metric in metrics or (*ScenarioComparison.DEFAULT_METRICS, "cost_per_unit", "profit"):
        label = "OTIF" if metric == "otif" else metric.replace("_", " ").capitalize()
        body += f"<tr><td>{escape(label)}</td>"
        for index, group in enumerate(groups):
            values = [planning[r].get(metric) if metric in planning_keys
                      else getattr(r, metric) if metric in ReplicationResult.METRICS
                      or metric in ("throughput", "scrap_rate") else r.economics(costs[index])[metric]
                      for r in group]
            avg = None if None in values else mean(values)
            if index == 0:
                base = avg
            cell = "—" if avg is None else f"{avg:,.2f}"
            if avg is not None and len(values) > 1:
                margin = _t_critical_95(len(values)-1)*stdev(values)/sqrt(len(values))
                cell += f" [{avg-margin:,.2f}, {avg+margin:,.2f}]"
            if index and avg is not None and base is not None:
                cell += f" · Δ {avg-base:+,.2f}"
            body += f"<td>{cell}</td>"
        body += "</tr>"
    body += """</table></div><script>
const slider=document.querySelector('#time'), play=document.querySelector('#play');
const frames=[...document.querySelectorAll('iframe')];
let active=false, last=performance.now();
function sync(){
  document.querySelector('#clock').textContent=Number(slider.value).toFixed(1)+' s';
  for(const f of frames) f.contentWindow.seekReplay?.(Number(slider.value));
}
slider.oninput=sync;
play.onclick=()=>{
  if(+slider.value>=+slider.max) slider.value=slider.min;
  active=!active; play.textContent=active?'Pause':'Play';
};
function loop(now){
  if(active){
    slider.value=+slider.value+(now-last)*document.querySelector('#speed').value/1000;
    sync();
    if(+slider.value>=+slider.max){ active=false; play.textContent='Play'; }
  }
  last=now; requestAnimationFrame(loop);
}
window.addEventListener('load',sync); sync(); requestAnimationFrame(loop);
</script>"""
    return write_page(path, "Scenario comparison", body)
