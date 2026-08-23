import math

import pytest

from manufacturing_sim_s import LayoutError, Machine, Plant, Sink, Source


def test_distance_models_use_component_centers():
    first = Source("A", (0, 0), 2, 2, arrivals=10)
    second = Sink("B", (6, 8), 2, 2)
    manhattan = Plant("P", 20, 20, clearance=0)
    euclidean = Plant("P", 20, 20, distance_method="euclidean", clearance=0)
    assert manhattan.distance(first, second) == 14
    assert euclidean.distance(first, second) == 10


def test_layout_rejects_boundary_and_clearance_violations():
    plant = Plant("P", 30, 20)
    first = Source("A", (2, 2), 5, 5, arrivals=10)
    second = Sink("B", (12, 2), 5, 5)
    plant.add(first, second)
    with pytest.raises(LayoutError, match="6-ft clearance"):
        plant._validate_layout()
    second.position = (26, 2)
    with pytest.raises(LayoutError, match="outside Plant"):
        plant._validate_layout()


def test_scenario_copy_accepts_original_component_reference():
    plant = Plant("Baseline", 50, 30)
    source = Source("Source", (2, 10), 5, 5, arrivals=10)
    sink = Sink("Sink", (30, 10), 5, 5)
    plant.add(source, sink)
    clone = plant.copy()
    clone.name = "Redesign"
    moved = clone.move(sink, (40, 10))
    assert moved.position == (40, 10)
    assert sink.position == (30, 10)
