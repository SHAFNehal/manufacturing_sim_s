"""Draft v1. Missing fields are valid while a conversation is in progress."""
from copy import deepcopy

from ..tables import COLUMNS
from .station_fields import PROFILES, MachineCycle, BATCH, RELIABILITY, RULES, SHIFTS, settings_fields
from ..handling import VEHICLES, FIXED, ASRS, VerticalLift
from ..components import CREW_ROLES


def _object(**properties):
    return {"type": "object", "additionalProperties": False, "properties": properties}


def _records(value, pattern):
    return {"type": "object", "propertyNames": {"pattern": pattern}, "additionalProperties": value}


_ID = r"[A-Za-z][A-Za-z0-9_-]*"
_TEXT = {"type": "string", "pattern": r"\S"}
_POSITIVE = {"type": "number", "exclusiveMinimum": 0}
_NONNEGATIVE = {"type": "number", "minimum": 0}
_COUNT = {"type": "integer", "minimum": 1}
_POSITION = {"type": "array", "minItems": 2, "maxItems": 2, "items": _NONNEGATIVE}
FIELDS = {
    "Source": {"arrivals": _POSITIVE, "batch_size": _COUNT},
    "Machine": {"processing_time": _NONNEGATIVE, "capacity": _COUNT,
                "queue_discipline": {"enum": ["FIFO", "LIFO", "SPT", "EDD", "PRIORITY"]},
                "worker": _TEXT, "tool_wear_rate": _NONNEGATIVE},
    "Buffer": {"capacity": _COUNT},
    "Sink": {},
    "Worker": {"speed": _POSITIVE, "skills": _TEXT},
}
FIELDS["Worker"].update(SHIFTS)
FIELDS["Machine"].update(required_skill=_TEXT, setup_worker=_TEXT, changeovers=_TEXT,
                         **SHIFTS, **RELIABILITY, **settings_fields(MachineCycle))
FIELDS["Separator"] = dict(FIELDS["Machine"], outputs={"type": "integer", "minimum": 2, "maximum": 10000},
                           output_products=_TEXT)
FIELDS["Combiner"] = dict(FIELDS["Machine"], output_product=_TEXT)
FIELDS["Machine"].update(RULES)
for kind, profile in PROFILES.items():
    FIELDS[kind] = dict(FIELDS["Machine"], **settings_fields(profile))
FIELDS["Machine"].update(BATCH)
for kind in VEHICLES:
    FIELDS[kind] = dict(speed=_POSITIVE, capacity=_COUNT, dwell_time=_NONNEGATIVE,
                        load_time=_NONNEGATIVE, unload_time=_NONNEGATIVE)
FIELDS["RobotArm"]["reach"] = _POSITIVE
FIELDS["RailGuidedVehicle"]["axis"] = {"enum": ["x", "y"]}
for kind, cls in FIXED.items():
    if cls is ASRS:
        FIELDS[kind] = dict(capacity=_COUNT, store_time=_NONNEGATIVE, retrieve_time=_NONNEGATIVE)
    else:
        FIELDS[kind] = dict(speed=_POSITIVE, capacity=_COUNT, length=_POSITIVE,
                            accumulating={"type": "boolean"}, mtbf=_POSITIVE, mttr=_NONNEGATIVE)
for kind, cls in {**VEHICLES, "VerticalLift": VerticalLift}.items():
    FIELDS[kind].update(operating_mode={"enum": list(cls.allowed_modes)},
                        load_time=_NONNEGATIVE, unload_time=_NONNEGATIVE,
                        **{role: _TEXT for role in CREW_ROLES})
    if "manual" in cls.allowed_modes:
        FIELDS[kind]["operator_skill"] = _TEXT
DRIVEN = [name for name, cls in VEHICLES.items() if cls.operating_mode == "manual"]
_CELL = {"str": {"type": "string"}, "float": {"type": "number"},
         "int": {"type": "integer"}, "dict": {"type": "object"}}
_PRODUCTION = _object(**{
    name: {"type": "array", "items": _object(**{k: _CELL[v] for k, v in spec.items()})}
    for name, spec in COLUMNS.items()
})
_BASE = dict(name=_TEXT, position=_POSITION, width=_POSITIVE, depth=_POSITIVE)
_COMPONENT = _object(type={"enum": list(FIELDS)}, **_BASE,
                     **{k: v for fields in FIELDS.values() for k, v in fields.items()})
_COMPONENT["allOf"] = [
    {"if": {"required": ["type"], "properties": {"type": {"const": kind}}},
     "then": _object(type={"const": kind}, **_BASE, **fields)}
    for kind, fields in FIELDS.items()
]

DRAFT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Manufacturing Simulator (Small) plant draft",
    "description": "Omit unknown fields. Positions are lower-left corners. Routes use component IDs. For assemblies use draft_version 2, production tables in seconds, source names, and BOM parent matching Combiner output_product. Default manual carriers use vehicleID+workerID or an operator component ID for " + ", ".join(DRIVEN) + ". Use carrier ID alone with an assigned operator or in automatic or semi_automatic mode. Semi-automatic equipment requires loading_worker or unloading_worker with positive handling time. Worker skills are comma-separated. Crane operators need crane_operator and crane handlers need rigging. Include conveyors, lifts and ASRS in product routes. For equipment use processing_time for the base cycle only. Cuts use tool:seconds comma lists. Rates are per minute. Shift windows use start-end pairs separated by commas. Use worker IDs for loader, unloader, cleaner, technician, setup_worker and repair_worker. Use unattended for load-and-leave work. Separator takes outputs (count) or output_products (comma list).",
    "required": ["draft_version"],
    **_object(
        draft_version={"enum": [1, 2]},
        production=_PRODUCTION,
        pools=_records({"type": "array", "minItems": 1, "uniqueItems": True, "items": _TEXT}, f"^{_ID}$"),
        plant=_object(name=_TEXT, width=_POSITIVE, height=_POSITIVE, clearance=_NONNEGATIVE,
                      conwip_limit=_COUNT, daily_hours={"type": "number", "minimum": 0.25, "maximum": 24},
                      distance_method={"enum": ["manhattan", "euclidean"]}),
        units=_object(length={"enum": ["ft", "m"]}, time={"enum": ["s", "min"]}),
        components=_records(_COMPONENT, f"^(?!direct$){_ID}$"),
        products=_records({"type": "array", "items": _TEXT, "minItems": 2}, f"^{_ID}$"),
        connections=_records(_TEXT, f"^{_ID}>{_ID}$"),
        provenance=_records({"enum": ["observed", "inferred", "default", "supplied", "confirmed"]},
                            r"^(plant|units|components|products|connections|production|pools)\..+$"),
    ),
}


def draft_schema() -> dict:
    """Return an independent, JSON-compatible schema for tool clients."""
    return deepcopy(DRAFT_SCHEMA)
