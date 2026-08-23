import pytest

from manufacturing_sim_s import (
    AGV,
    Machine,
    Plant,
    PlantConfigurationError,
    Product,
    ResourceAssignmentError,
    RoutingError,
    Sink,
    SkillError,
    Source,
    Worker,
)


def configured_components():
    source = Source("Source", (2, 10), 5, 5, arrivals=30)
    machine = Machine("Machine", (20, 10), 6, 6, processing_time=20)
    sink = Sink("Sink", (40, 10), 5, 5)
    product = Product("A", [source, machine, sink])
    return source, machine, sink, product


def test_missing_route_connection_is_explained():
    plant = Plant("P", 60, 30)
    source, machine, sink, product = configured_components()
    plant.add(source, machine, sink, product)
    with pytest.raises(RoutingError, match="plant.connect"):
        plant.validate()


def test_connection_cannot_omit_movement_resource():
    plant = Plant("P", 60, 30)
    source, machine, sink, product = configured_components()
    plant.add(source, machine, sink, product)
    plant.connect(source, machine)
    plant.connect(machine, sink)
    with pytest.raises(ResourceAssignmentError, match="no Worker"):
        plant.validate()


def test_worker_skills_are_validated_before_run():
    plant = Plant("P", 60, 30)
    source, machine, sink, product = configured_components()
    worker = Worker("Worker", (1, 1), skills=["cutting"])
    plant.add(source, machine, sink, worker, product)
    plant.connect(source, machine, worker=worker)
    plant.connect(machine, sink, worker=worker)
    with pytest.raises(SkillError, match="transport"):
        plant.validate()


def test_agv_is_valid_autonomous_transport():
    plant = Plant("P", 60, 30)
    source, machine, sink, product = configured_components()
    agv = AGV("AGV", (1, 1))
    plant.add(source, machine, sink, agv, product)
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    assert "validation passed" in plant.validate()


def test_assigned_machine_worker_must_be_added_to_plant():
    plant = Plant("P", 60, 30)
    source, machine, sink, product = configured_components()
    operator = Worker("Operator", (1, 1), skills="all")
    agv = AGV("AGV", (3, 2))
    machine.worker = operator
    plant.add(source, machine, sink, agv, product)
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    with pytest.raises(ResourceAssignmentError, match="not added"):
        plant.validate()


def test_product_specific_processing_time_is_validated_before_run():
    plant = Plant("P", 60, 30)
    source = Source("Source", (2, 10), 5, 5, arrivals=30)
    machine = Machine("Machine", (20, 10), 6, 6, processing_times={"B": 20})
    sink = Sink("Sink", (40, 10), 5, 5)
    agv = AGV("AGV", (1, 1))
    product = Product("A", [source, machine, sink])
    plant.add(source, machine, sink, agv, product)
    plant.connect(source, machine, transporter=agv)
    plant.connect(machine, sink, transporter=agv)
    with pytest.raises(PlantConfigurationError, match="no processing time"):
        plant.validate()
