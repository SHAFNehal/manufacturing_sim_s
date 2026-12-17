"""Offline review, approval and processing rules on a common machining line."""
import json
from pathlib import Path
from runpy import run_path

import matplotlib.pyplot as plt
import pytest
from jsonschema import Draft202012Validator

from manufacturing_sim_s import Plant, PlantConfigurationError, SimulationError
from manufacturing_sim_s.ai import PlantDraft, draft_schema

machining_draft = run_path(str(Path(__file__).resolve().parents[1] / "examples/plant_draft.py"))["machining_draft"]


def test_clarification_preview_and_approval(tmp_path):
    Draft202012Validator.check_schema(draft_schema())
    assert len(PlantDraft().review().questions) == 4
    draft = machining_draft()
    review = draft.review()
    assert not review.ready and "processing time" in review.questions[0]
    with pytest.raises(PlantConfigurationError, match="processing time"):
        draft.approve()
    draft.update("components.mill.processing_time", 0.75)
    draft = PlantDraft.load(draft.save(tmp_path / "work/draft.json"))
    assert draft.review().ready
    assert any("inferred" in q for q in draft.review().questions)
    figure, axes = draft.preview()
    assert axes.get_xlim()[1] == pytest.approx(30 / 0.3048)
    # The sample's output dock is northeast of the mill. Preview axes use feet.
    assert any(patch.get_xy() == pytest.approx((24 / 0.3048, 8 / 0.3048))
               for patch in axes.patches if hasattr(patch, "get_xy"))
    plt.close(figure)
    with pytest.raises(PlantConfigurationError, match="approve"):
        draft.build()
    draft.approve()
    plant = draft.build()
    assert plant.products[0].route[1].processing_time.value == 45
    assert plant.connections[0].transporter.speed == pytest.approx(90 / 60 / 0.3048)
    assert plant.run(duration=600, seed=42).units_produced == 10
    draft.update("components.mill.name", "Mill 2")
    with pytest.raises(PlantConfigurationError, match="approve"):
        draft.build()
    draft.approve()
    assert draft.build().products[0].route[1].name == "Mill 2"


def test_invalid_layout_handlers_and_fields():
    draft = machining_draft()
    draft.update("components.mill.processing_time", 1)
    draft.update("components.mill.position", [2, 4])
    assert "clearance" in draft.review().questions[0]
    draft.update("components.mill.position", [11, 4])
    draft.update("connections.input>mill", "missing")
    review = draft.review()
    assert not review.ready and "material move" in review.questions[0]
    assert any(issue.path == "connections.input>mill" for issue in review.issues)
    with pytest.raises(PlantConfigurationError, match="processing_time"):
        draft.update("components.mill.processing_time", -1)
    with pytest.raises(PlantConfigurationError, match="finite"):
        draft.update("plant.height", float("inf"))
    with pytest.raises(PlantConfigurationError, match="unexpected"):
        draft.update("components.mill.code", "unsupported")
    assert draft.to_dict()["components"]["mill"]["processing_time"] == 1


def test_rule_isolated_by_slot_and_run_and_preserved_in_config(tmp_path):
    draft = machining_draft()
    draft.update("components.mill.processing_time", 1)
    draft.update("components.mill.capacity", 2)
    draft.update("components.mill.tool_wear_rate", 0.1)
    draft.update("components.input.batch_size", 2)
    draft.update("connections.input>mill", "direct")
    draft.update("connections.mill>output", "direct")
    draft.approve()
    plant = draft.build()
    path = plant.save_config(tmp_path / "plant.json")
    loaded = Plant.load_config(path)
    for model in (plant, plant, loaded):
        run = model.run(120, seed=42)
        assert sorted(p.processing_time for p in run.parts) == pytest.approx([60, 60, 66, 66])
    config = json.loads(path.read_text())
    mill = next(c for c in config["components"] if c["name"] == "Mill")
    mill["processing_rule"]["type"] = "arbitrary.module"
    path.write_text(json.dumps(config))
    with pytest.raises(PlantConfigurationError, match="processing rule"):
        Plant.load_config(path)

    class InvalidRule:
        def processing_time(self, cycle):
            return float("nan")

    plant.products[0].route[1].processing_rule = InvalidRule()
    with pytest.raises(SimulationError, match="nonnegative"):
        plant.run(60)
    with pytest.raises(PlantConfigurationError, match="custom processing rule"):
        plant.save_config(path)
