"""A beginner-friendly manufacturing simulation framework built on SimPy."""

from .components import AGV, Buffer, Forklift, Machine, Part, Product, Sink, Source, Worker
from .distributions import Constant, Distribution, Exponential, Normal, Triangular, Uniform
from .exceptions import (
    DistributionError,
    LayoutError,
    ManufacturingSimError,
    PlantConfigurationError,
    ResourceAssignmentError,
    RoutingError,
    SimulationError,
    SkillError,
)
from .plant import Plant
from .results import ReplicationResult, ScenarioComparison, SimulationResult, compare
from .routing import (
    ConditionalRoute,
    Connection,
    ProbabilisticRoute,
    ReworkRoute,
    Route,
    ScrapRoute,
)

__version__ = "0.1.1"

__all__ = [
    "AGV",
    "Buffer",
    "ConditionalRoute",
    "Connection",
    "Constant",
    "Distribution",
    "DistributionError",
    "Exponential",
    "Forklift",
    "LayoutError",
    "Machine",
    "ManufacturingSimError",
    "Normal",
    "Part",
    "Plant",
    "PlantConfigurationError",
    "ProbabilisticRoute",
    "Product",
    "ReplicationResult",
    "ResourceAssignmentError",
    "ReworkRoute",
    "Route",
    "RoutingError",
    "ScenarioComparison",
    "ScrapRoute",
    "SimulationError",
    "SimulationResult",
    "Sink",
    "SkillError",
    "Source",
    "Triangular",
    "Uniform",
    "Worker",
    "compare",
]
