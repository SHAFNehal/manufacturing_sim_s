"""Flat machine fields shared by the desktop table, assistant and MCP schema."""
from dataclasses import fields

from ..equipment import PROFILES, MachineCycle
from ..exceptions import PlantConfigurationError as Invalid
from ..operations import Batch, Inspection, Maintenance
from ..policies import FailureProfile, ShiftSchedule

TEXT = {"type": "string", "pattern": r"\S"}
POSITIVE = {"type": "number", "exclusiveMinimum": 0}
NONNEGATIVE = {"type": "number", "minimum": 0}
FRACTION = {"type": "number", "minimum": 0, "maximum": 1}
BOOL = {"type": "boolean"}
SHIFTS = dict(shift_windows=TEXT, shift_cycle=POSITIVE, shift_preempt=BOOL)
RELIABILITY = dict(mtbf=POSITIVE, mttr=NONNEGATIVE, repair_worker=TEXT, repair_skill=TEXT,
                   failure_mode={"enum": ["busy_time", "calendar_time"]}, failure_preempt=BOOL)
RULES = dict(service_interval=POSITIVE, service_time=POSITIVE, defect=FRACTION, detection=FRACTION)
BATCH = dict(batch_min={"type": "integer", "minimum": 1}, batch_max={"type": "integer", "minimum": 1})


def settings_fields(cls):
    schema = {}
    for f in fields(cls):
        if f.type is int:
            schema[f.name] = {"type": "integer", "minimum": int(f.default > 0)}
        elif f.type is float:
            schema[f.name] = {"type": "number"} if f.name in ("bias", "nominal") else NONNEGATIVE
        else:
            schema[f.name] = BOOL if f.type is bool else TEXT
    return schema


def read_settings(cls, params, components, length, time):
    values = {}
    for field in fields(cls):
        k = field.name
        if k not in params:
            continue
        v = params.pop(k)
        if field.type is int:
            v = int(v)
        if k in ("loader", "unloader", "cleaner", "technician"):
            v = components.get(v, {}).get("name", v)
        if k.endswith("_time") or k in ("tool_change", "die_change", "rest_after"):
            v *= time
        if k in ("reach", "pick_distance", "place_distance", "seam_length", "path_length", "feed", "weld_speed"):
            v *= length
        values[k] = v
    return cls(**values)


def configure(kind, params, components, operations, length, time):
    """Compile public form values into typed settings. CNC cut strings always use seconds."""
    if "shift_windows" in params:
        try:
            windows = [tuple(float(t)*time for t in pair.split("-"))
                       for pair in params.pop("shift_windows").split(",")]
            params["shift_schedule"] = ShiftSchedule(windows, params.pop("shift_cycle", 86400/time)*time,
                                                     params.pop("shift_preempt", False))
        except ValueError as exc:
            raise Invalid("Use shift windows like 0-240,270-480 in plant time units.") from exc
    elif "shift_cycle" in params or "shift_preempt" in params:
        raise Invalid("Provide shift windows for the repeating schedule.")
    if kind == "Worker":
        return
    params["cycle"] = read_settings(MachineCycle, params, components, length, time)
    if kind in PROFILES:
        params["equipment"] = read_settings(PROFILES[kind], params, components, length, time)
    name = params["name"]
    if "batch_min" in params or "batch_max" in params:
        low = int(params.pop("batch_min", 1))
        operations.batches[name] = Batch(low, int(params.pop("batch_max", low)))
    if "service_interval" in params or "service_time" in params:
        if not {"service_interval", "service_time"} <= params.keys():
            raise Invalid("Supply both service interval and duration.")
        operations.maintenance[name] = Maintenance(params.pop("service_interval")*time, params.pop("service_time")*time)
    if "defect" in params or "detection" in params:
        if "defect" not in params:
            raise Invalid("Supply an inspection defect probability.")
        operations.inspection[name] = Inspection(params.pop("defect"), params.pop("detection", 1))
    if params.keys() & RELIABILITY.keys():
        if not {"mtbf", "mttr"} <= params.keys():
            raise Invalid("Supply MTBF and MTTR for machine failures.")
        params.pop("repair_worker", None)
        params["failure_profile"] = FailureProfile(
            params.pop("mtbf")*time, params.pop("mttr")*time, mode=params.pop("failure_mode", "busy_time"),
            preempt=params.pop("failure_preempt", True), required_skill=params.pop("repair_skill", None))
    params.pop("setup_worker", None)
    if "changeovers" in params:
        try:
            pairs = {}
            for pair in params.pop("changeovers").split(","):
                route, value = pair.split(":")
                a, b = route.split(">")
                pairs[a.strip(), b.strip()] = float(value)*time
            params["setup_times"] = pairs
        except ValueError as exc:
            raise Invalid("Use changeovers like A>B:5,B>A:10.") from exc
