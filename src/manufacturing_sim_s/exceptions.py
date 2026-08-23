"""Readable exception types used by the public API."""


class ManufacturingSimError(Exception):
    """Base class for all framework errors."""


class PlantConfigurationError(ManufacturingSimError):
    """Raised when a plant configuration is incomplete or inconsistent."""


class LayoutError(PlantConfigurationError):
    """Raised when a component is outside the plant or violates clearance."""


class RoutingError(PlantConfigurationError):
    """Raised when a product route cannot be transported as configured."""


class ResourceAssignmentError(PlantConfigurationError):
    """Raised when a required worker or transporter is missing or invalid."""


class SkillError(ResourceAssignmentError):
    """Raised when an assigned worker lacks a required skill."""


class DistributionError(PlantConfigurationError):
    """Raised when a probability distribution has invalid parameters."""


class SimulationError(ManufacturingSimError):
    """Raised when a valid plant cannot complete a simulation."""
