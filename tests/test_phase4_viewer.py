"""Phase 4 tests: self-contained interactive 2D HTML5 Canvas viewer."""

from __future__ import annotations

import json
import re

from manufacturing_sim_s import AGV, Buffer, Machine, Plant, Product, Sink, Source
from manufacturing_sim_s.viewer import build_viewer_payload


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
    assert "<canvas" in html
    assert "const DATA =" in html
    # Zero external script or stylesheet dependencies
    assert not re.search(r"<script[^>]+src=", html, re.IGNORECASE)
    assert not re.search(r"<link[^>]+href=", html, re.IGNORECASE)

    # Verify view() with open_browser=False writes cleanly
    viewed = result.view(tmp_path / "viewed.html", open_browser=False)
    assert viewed.exists()
