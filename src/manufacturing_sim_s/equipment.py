"""Built-in station recipes. Times are seconds, length is feet and rates are per minute."""
from dataclasses import dataclass, fields
from math import isfinite

from .exceptions import PlantConfigurationError as Invalid


class Settings:
    def __post_init__(self):
        for f in fields(self):
            v = getattr(self, f.name)
            if f.type in (int, float):
                minimum = 1 if f.type is int and f.default > 0 else 0
                if (type(v) not in (int, float) or (f.type is int and type(v) is not int)
                        or not isfinite(v) or (v < minimum and f.name not in ("nominal", "bias"))):
                    raise Invalid(f"Invalid {f.name} on {type(self).__name__}.")
            elif type(v) is not f.type:
                raise Invalid(f"Invalid {f.name} on {type(self).__name__}.")


@dataclass(frozen=True)
class MachineCycle(Settings):
    """Optional tasks per slot. Worker and pool references use plant names."""
    load_time: float = 0
    unload_time: float = 0
    clean_time: float = 0
    clean_every: int = 1
    unattended: bool = False
    loader: str = ""
    unloader: str = ""
    cleaner: str = ""
    technician: str = ""
    fixture: str = ""
    consumable: str = ""
    units_per_cycle: int = 1
    machine_paced: bool = False


@dataclass(frozen=True)
class CNC(Settings):
    """Comma-separated tool:seconds cuts after the base cycle. Tool life counts uses."""
    cuts: str = ""
    magazine: int = 8
    tool_life: int = 0
    tool_change: float = 0
    replacement_time: float = 0

    def operations(self):
        if not self.cuts:
            return []
        try:
            pairs = [entry.strip().rsplit(":", 1) for entry in self.cuts.split(",")]
            ops = [(tool.strip(), float(duration)) for tool, duration in pairs]
        except ValueError as exc:
            raise Invalid("Use tool:seconds pairs such as drill:5,finish:3.") from exc
        if (len(set(tool for tool, _ in ops)) > self.magazine
                or any(not tool or not 0 < seconds < float("inf") for tool, seconds in ops)):
            raise Invalid("Check CNC tool names, durations and magazine size.")
        return ops

    def __post_init__(self):
        super().__post_init__()
        self.operations()


@dataclass(frozen=True)
class Lathe(CNC):
    """Turning time adds revolutions divided by spindle RPM."""
    revolutions: float = 0
    rpm: float = 600


@dataclass(frozen=True)
class Mill(CNC):
    """Milling time adds tool path length divided by feed in feet per minute."""
    path_length: float = 0
    feed: float = 1


@dataclass(frozen=True)
class Press(Settings):
    """Stroke count and product-dependent die change."""
    strokes: int = 1
    strokes_per_minute: float = 60
    die_change: float = 0


@dataclass(frozen=True)
class InjectionMolder(Settings):
    """One shot yields a unit from each cavity after cooling."""
    cavities: int = 1
    cooling_time: float = 0


@dataclass(frozen=True)
class Furnace(Settings):
    """Batch heating, base soak time and cooling."""
    batch_min: int = 1
    batch_max: int = 1
    heating_time: float = 0
    cooling_time: float = 0


@dataclass(frozen=True)
class RobotCell(Settings):
    """Shared robot working within a radial reach from the station center."""
    robot: str = ""
    reach: float = 6
    pick_distance: float = 0
    place_distance: float = 0
    pick_time: float = 0
    place_time: float = 0


@dataclass(frozen=True)
class Welder(Settings):
    """Add arc time for a seam. Set fixture and consumable on MachineCycle."""
    seam_length: float = 0
    weld_speed: float = 1


@dataclass(frozen=True)
class Gauge(Settings):
    """Measure a numeric part attribute with normal error and per-cycle drift."""
    dimension: str = "dimension"
    nominal: float = 0
    tolerance: float = 0
    deviation: float = 0
    bias: float = 0
    drift: float = 0
    calibrate_every: int = 0
    calibration_time: float = 0


@dataclass(frozen=True)
class Packer(Settings):
    """Group same-product units in complete packages, preserving individual identity."""
    pack_size: int = 1


@dataclass(frozen=True)
class Palletizer(Settings):
    """One pallet cycle groups a complete stack of rectangular layers."""
    rows: int = 1
    columns: int = 1
    layers: int = 1
    layer_time: float = 0


@dataclass(frozen=True)
class Printer3D(Settings):
    """A build tray uses material units per part and deposits at a fixed rate."""
    tray_size: int = 1
    material_per_part: int = 1
    deposition_rate: float = 1


@dataclass(frozen=True)
class ManualStation(Settings):
    """Per-worker learning, fatigue and mandatory recovery after a work interval."""
    learning: float = 0
    minimum_factor: float = 0.7
    fatigue_per_hour: float = 0
    ergonomic_factor: float = 1
    rest_after: float = 0
    rest_time: float = 0


PROFILES = {c.__name__: c for c in (
    CNC, Lathe, Mill, Press, InjectionMolder, Furnace, RobotCell, Welder, Gauge,
    Packer, Palletizer, Printer3D, ManualStation,
)}


def batch_sizes(profile):
    if isinstance(profile, Furnace):
        return profile.batch_min, profile.batch_max
    if isinstance(profile, Printer3D):
        return 1, profile.tray_size
    if isinstance(profile, Packer):
        return profile.pack_size, profile.pack_size
    if isinstance(profile, Palletizer):
        size = profile.rows * profile.columns * profile.layers
        return size, size
    return 1, 1


def validate_equipment(machine, plant, crew):
    from .components import Machine
    profile, cycle = machine.equipment, machine.cycle
    if not isinstance(cycle, MachineCycle):
        raise Invalid("Use MachineCycle for cycle settings.")
    if profile is not None and (type(profile) not in PROFILES.values() or type(machine) is not Machine):
        raise Invalid("Assign a built-in equipment profile to an ordinary Machine.")
    if cycle.units_per_cycle > 100000:
        raise Invalid("Use at most 100000 consumable units per cycle.")
    if isinstance(profile, Printer3D) and profile.material_per_part * profile.tray_size * cycle.units_per_cycle > 100000:
        raise Invalid("Use at most 100000 units of material per tray.")
    for name in ("feed", "rpm", "strokes_per_minute", "weld_speed", "deposition_rate"):
        if getattr(profile, name, 1) <= 0:
            raise Invalid(f"{name} must be positive.")
    if isinstance(profile, ManualStation):
        if (not machine.worker or cycle.unattended or not 0 < profile.minimum_factor <= 1
                or not profile.ergonomic_factor or bool(profile.rest_after) != bool(profile.rest_time)):
            raise Invalid("Manual stations need an operator, positive factors and paired work/rest times.")
    if isinstance(profile, RobotCell) and max(profile.pick_distance, profile.place_distance) > profile.reach:
        raise Invalid(f"Pick or place outside reach of {machine.name}.")
    minimum, maximum = batch_sizes(profile)
    if minimum > maximum or max(maximum, getattr(profile, "cavities", 1)) > 10000:
        raise Invalid("Check batch or cavity count (maximum 10000).")
    if maximum > 1 and machine.name in plant.operations.batches:
        raise Invalid("Set the batch on the equipment or in Operations only once.")
    if isinstance(profile, InjectionMolder) and machine.name in plant.operations.batches:
        raise Invalid("A molding cycle takes one input shot.")
    resources = {w.name: w for w in [*plant.components, *plant.pools]}
    for role in ("loader", "unloader", "cleaner", "technician"):
        name = getattr(cycle, role)
        if name:
            if name not in resources:
                raise Invalid(f"Unknown {role} {name}.")
            crew(resources[name], None, role)
    if cycle.consumable:
        plan = plant.production_plan
        if not plan or not any(row.sku == cycle.consumable for row in plan.inventory):
            raise Invalid(f"Provide a stock account for {cycle.consumable}.")


def output_factor(route):
    """Finished units per input on a deterministic same-product route."""
    from .components import Separator
    from .routing import RouteDecision
    if any(isinstance(step, RouteDecision) for step in route):
        return 1
    factor = 1
    for step in route:
        if isinstance(step, Separator) and isinstance(step.outputs, int):
            factor *= step.outputs
        elif isinstance(getattr(step, "equipment", None), InjectionMolder):
            factor *= step.equipment.cavities
    return factor
