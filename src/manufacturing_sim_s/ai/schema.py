"""Draft v1. Missing fields are valid while a conversation is in progress."""
from copy import deepcopy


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
    "Worker": {"speed": _POSITIVE},
    "AGV": {"speed": _POSITIVE, "capacity": _COUNT},
}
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
    "description": "Omit unknown fields. Positions are lower-left corners. Routes use component IDs.",
    "required": ["draft_version"],
    **_object(
        draft_version={"const": 1},
        plant=_object(name=_TEXT, width=_POSITIVE, height=_POSITIVE, clearance=_NONNEGATIVE,
                      conwip_limit=_COUNT, daily_hours={"type": "number", "minimum": 0.25, "maximum": 24},
                      distance_method={"enum": ["manhattan", "euclidean"]}),
        units=_object(length={"enum": ["ft", "m"]}, time={"enum": ["s", "min"]}),
        components=_records(_COMPONENT, f"^(?!direct$){_ID}$"),
        products=_records({"type": "array", "items": _TEXT, "minItems": 2}, f"^{_ID}$"),
        connections=_records(_TEXT, f"^{_ID}>{_ID}$"),
        provenance=_records({"enum": ["observed", "inferred", "default", "supplied", "confirmed"]},
                            r"^(plant|units|components|products|connections)\..+$"),
    ),
}


def draft_schema() -> dict:
    """Return an independent, JSON-compatible schema for tool clients."""
    return deepcopy(DRAFT_SCHEMA)
