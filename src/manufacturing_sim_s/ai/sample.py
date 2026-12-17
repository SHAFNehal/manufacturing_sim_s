"""Prepared local demonstration data."""
from .draft import PlantDraft


def machining_draft():
    return PlantDraft({
        "draft_version": 1,
        "plant": {"name": "Bracket machining", "width": 30, "height": 12},
        "units": {"length": "m", "time": "min"},
        "components": {
            "input": {"type": "Source", "position": [1, 4], "width": 2, "depth": 2, "arrivals": 1},
            "mill": {"type": "Machine", "name": "Mill", "position": [11, 4], "width": 3, "depth": 2},
            "output": {"type": "Sink", "position": [24, 8], "width": 2, "depth": 2},
            "cart": {"type": "AGV", "position": [1, 1], "speed": 90},
        },
        "products": {"Bracket": ["input", "mill", "output"]},
        "connections": {"input>mill": "cart", "mill>output": "cart"},
        "provenance": {"components.mill.position": "inferred"},
    })
