import re

import matplotlib.pyplot as plt

from manufacturing_sim_s import AGV, Buffer, Machine, Plant, Product, Sink, Source
from manufacturing_sim_s.viewer import build_viewer_payload


def visual_result():
    plant = Plant("Visual", 70, 30)
    source = Source("Source", (2, 10), 4, 4, arrivals=1000)
    machine = Machine("Machine", (22, 10), 6, 6, processing_time=10)
    sink = Sink("Sink", (45, 10), 4, 4)
    agv = AGV("AGV", (2, 2), speed=20)
    product = Product("A", [source, machine, sink])
    plant.add(source, machine, sink, agv, product)
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    return plant.run(duration=1, seed=1)


def test_static_and_analytical_visualizations_render():
    result = visual_result()
    figures = [
        result.plant.visualize()[0],
        result.snapshot(at=1)[0],
        result.plot_queue_lengths()[0],
        result.plot_wip()[0],
        result.plot_cumulative_production()[0],
        result.plot_utilization()[0],
        result.plot_lead_times()[0],
        result.plot_machine_states()[0],
        result.plot_travel()[0],
        result.spaghetti_diagram()[0],
        result.worker_spaghetti_diagram()[0],
    ]
    assert all(figure.axes for figure in figures)
    legends = [axis.get_legend() for figure in figures for axis in figure.axes if axis.get_legend()]
    assert legends
    assert all(legend.get_bbox_to_anchor()._bbox.y0 > 1 for legend in legends)
    plt.close("all")


def test_animation_exports_gif_and_mp4(tmp_path):
    result = visual_result()
    result.scenario_name = "Visual / Scenario"
    artifacts = result.animate(frames=4, fps=2, output_dir=tmp_path)
    assert artifacts.gif_path.exists() and artifacts.gif_path.stat().st_size > 0
    assert artifacts.mp4_path.exists() and artifacts.mp4_path.stat().st_size > 0
    plt.close("all")


def test_export_html_is_self_contained_and_embeds_valid_payload(tmp_path):
    plant = Plant("ViewerDemo", 120, 50, distance_method="astar")
    src = Source("Receiving", (4, 20), 8, 8, arrivals=30)
    m1 = Machine("Cutting", (32, 20), 10, 10, processing_time=15)
    buf = Buffer("WIP", (60, 18), 8, 14, capacity=4)
    m2 = Machine("Assembly", (84, 20), 10, 10, processing_time=20)
    snk = Sink("Shipping", (106, 20), 8, 8)
    agv = AGV("AGV 1", (4, 4), speed=8)
    prod = Product("Bracket", [src, m1, buf, m2, snk])
    plant.add(src, m1, buf, m2, snk, agv, prod)
    for o, d in zip(prod.route, prod.route[1:]):
        plant.connect(o, d, transporter=agv)

    result = plant.run(duration=180, seed=42)
    payload = build_viewer_payload(result)
    assert payload["name"] == "ViewerDemo"
    assert len(payload["stationary"]) == 5
    assert len(payload["mobile"]) == 1
    assert len(payload["mobile"][0]["segs"]) > 0
    assert payload["summary"]["units_produced"] == 6

    out = result.export_html(tmp_path / "demo.html")
    assert out.exists()
    html = out.read_text(encoding="utf-8")
    assert 'alt="Manufacturing Simulator (Small)"' in html and 'src="data:image/png;base64,' in html
    assert "<canvas" in html
    assert "const DATA =" in html
    # Zero external script or stylesheet dependencies
    assert not re.search(r"<script[^>]+src=", html, re.IGNORECASE)
    assert not re.search(r"<link[^>]+href=", html, re.IGNORECASE)

    # Verify view() with open_browser=False writes cleanly
    viewed = result.view(tmp_path / "viewed.html", open_browser=False)
    assert viewed.exists()
