"""Material handling equipment. Dimensions in feet, durations in seconds."""
from dataclasses import dataclass, field
from math import dist, inf

from .components import AGV, Buffer, Conveyor, Forklift, MODES, Staffing
from .exceptions import PlantConfigurationError


@dataclass(eq=False)
class PalletJack(Forklift):
    """Walk-behind manual jack."""
    default_skill = "pallet_jack_operator"
    speed: float = 3
    width: float = 2.5
    depth: float = 5
    load_time: float = 8
    unload_time: float = 6


@dataclass(eq=False)
class ElectricPalletTruck(PalletJack):
    """Battery-powered pallet truck with an operator."""
    default_skill = "pallet_truck_operator"
    speed: float = 5
    battery_powered = True
    load_time: float = 4
    unload_time: float = 3


@dataclass(eq=False)
class HandCart(Forklift):
    """Small operator-pushed cart."""
    default_skill = "transport"
    speed: float = 3
    width: float = 2
    depth: float = 3
    capacity: int = 4
    load_time: float = 2
    unload_time: float = 2


@dataclass(eq=False)
class TuggerTrain(Forklift):
    """Consolidate multiple drop-offs from one origin in request order."""
    default_skill = "tugger_operator"
    capacity: int = 6
    speed: float = 6
    dwell_time: float = 20
    load_time: float = 5
    unload_time: float = 5
    multi_stop = True


@dataclass(eq=False)
class AMR(AGV):
    """Choose the free Manhattan elbow when the default turn is occupied."""

    def path(self, plant, start, end, blocked):
        path, distance = plant.path(start, end)
        if plant.distance_method == "manhattan" and len(path) == 3 and blocked(path):
            alternative = [start, (start[0], end[1]), end]
            if not blocked(alternative):
                return alternative, distance
        return path, distance


@dataclass(eq=False)
class OverheadCrane(AGV):
    """Bridge and trolley move sequentially. Include hoisting in handling times."""
    operating_mode: str = field(default="manual", kw_only=True)
    allowed_modes = MODES
    default_skill = "crane_operator"
    handling_skill = "rigging"
    battery_powered = False
    floor_traffic = False
    speed: float = 3
    load_time: float = 15
    unload_time: float = 15

    def path(self, plant, start, end, blocked):
        corner = (end[0], start[1])
        return [start, corner, end], dist(start, corner) + dist(corner, end)


@dataclass(eq=False)
class RobotArm(AGV):
    """Fixed base with a moving gripper and circular reach."""
    battery_powered = False
    floor_traffic = False
    reach: float = 10
    width: float = 2
    depth: float = 2
    load_time: float = 1
    unload_time: float = 1

    def __post_init__(self):
        super().__post_init__()
        if not 0 < self.reach < inf:
            raise PlantConfigurationError("Robot reach must be finite and positive.")

    def validate_stop(self, point):
        if dist(self.center, point) > self.reach:
            raise PlantConfigurationError(f"{self.name} cannot reach {point}.")

    def path(self, plant, start, end, blocked):
        return [start, end], dist(start, end)


@dataclass(eq=False)
class RailGuidedVehicle(AGV):
    """Powered rail along the x or y axis through the vehicle's initial center."""
    battery_powered = False
    allowed_modes = MODES
    default_skill = "rail_operator"
    axis: str = "x"

    def __post_init__(self):
        super().__post_init__()
        if self.axis not in ("x", "y"):
            raise PlantConfigurationError("Rail axis must be x or y.")

    def validate_stop(self, point):
        fixed = 1 if self.axis == "x" else 0
        if abs(point[fixed] - self.center[fixed]) > 1e-8:
            raise PlantConfigurationError(f"{self.name} stop {point} is off rail.")

    def path(self, plant, start, end, blocked):
        return [start, end], dist(start, end)


VEHICLES = {cls.__name__: cls for cls in (
    AGV, Forklift, PalletJack, ElectricPalletTruck, HandCart, TuggerTrain,
    AMR, OverheadCrane, RobotArm, RailGuidedVehicle,
)}


@dataclass(eq=False)
class ASRS(Buffer):
    """Finite automated store with one shared putaway/retrieval shuttle."""
    capacity: int = 24
    store_time: float = 12
    retrieve_time: float = 10

    def __post_init__(self):
        super().__post_init__()
        if self.capacity is None or not all(0 <= v < inf for v in (self.store_time, self.retrieve_time)):
            raise PlantConfigurationError("ASRS needs finite capacity and nonnegative cycle times.")


@dataclass(eq=False)
class VerticalLift(Conveyor, Staffing):
    """Single platform. Length is the vertical rise. Return empty before the next load."""
    capacity: int = 1
    default_skill = "lift_operator"
    load_time: float = field(default=0, kw_only=True)
    unload_time: float = field(default=0, kw_only=True)
    length: float = 12
    speed: float = 3

    def __post_init__(self):
        super().__post_init__()
        if self.capacity != 1:
            raise PlantConfigurationError("A vertical lift carries one unit per cycle.")


@dataclass(eq=False)
class GravityRoller(Conveyor):
    """Gravity rollers at an effective average speed."""
    speed: float = 1.5


@dataclass(eq=False)
class Chute(Conveyor):
    """Single-file gravity slide at an effective average speed."""
    speed: float = 6
    capacity: int = 1
    accumulating: bool = False


FIXED = {cls.__name__: cls for cls in (ASRS, Conveyor, VerticalLift, GravityRoller, Chute)}
