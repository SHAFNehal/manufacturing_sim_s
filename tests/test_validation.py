"""Plant geometry, connection rules and resource assignments."""
import pytest

from manufacturing_sim_s import (
    AGV, LayoutError, Machine, Plant, PlantConfigurationError, Product,
    ResourceAssignmentError, RoutingError, Sink, SkillError, Source, Worker,
)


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


def make_line(**timing):
    plant = Plant("Line", 60, 30)
    source = Source("Source", (2, 10), 5, 5, arrivals=30)
    machine = Machine("Machine", (20, 10), 6, 6, **timing)
    sink = Sink("Sink", (40, 10), 5, 5)
    plant.add(source, machine, sink, Product("A", [source, machine, sink]))
    return plant, source, machine, sink


def test_connections_require_a_valid_handler():
    plant, source, machine, sink = make_line(processing_time=20)
    with pytest.raises(RoutingError, match="plant.connect"):
        plant.validate()

    plant.connect(source, machine)
    plant.connect(machine, sink)
    with pytest.raises(ResourceAssignmentError, match="no Worker"):
        plant.validate()

    worker = Worker("Worker", (1, 1), skills=["cutting"])
    plant.connect(source, machine, worker=worker)
    plant.connect(machine, sink, worker=worker)
    with pytest.raises(SkillError, match="transport"):
        plant.validate()


def test_agv_transport_does_not_supply_a_machine_operator():
    plant, source, machine, sink = make_line(processing_time=20)
    agv = AGV("AGV", (1, 1))
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    assert "validation passed" in plant.validate()

    machine.worker = Worker("Operator", (1, 1), skills="all")
    with pytest.raises(ResourceAssignmentError, match="not added"):
        plant.validate()


def test_product_specific_processing_time_is_validated_before_run():
    plant, source, machine, sink = make_line(processing_times={"B": 20})
    agv = AGV("AGV", (1, 1))
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    with pytest.raises(PlantConfigurationError, match="no processing time"):
        plant.validate()
