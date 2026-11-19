"""Registry of wind code modules. The user picks one by key, e.g. "EN1991-1-4/CEN".

To add a code: write a WindCode subclass (see base.py), then register it here. Nothing else in
the calculator, the API or the web app needs to change: forms come from `parameters()`.
"""

from __future__ import annotations

from typing import Dict, List

from .base import WindCode
from .en1991_1_4 import ANNEXES, EN1991_1_4

_REGISTRY: Dict[str, WindCode] = {}

# Codes the architecture is ready for but which are not written yet. Listed so the app can show
# them as planned, never as available.
PLANNED = [
    {"key": "IS875-3/IN", "title": "IS 875 (Part 3):2015, India",
     "notes": "Needed first for the current CurtainWallFrameSizer study, which is designed to it."},
    {"key": "EN1991-1-4/IE", "title": "I.S. EN 1991-1-4 with Irish National Annex", "notes": ""},
    {"key": "EN1991-1-4/DE", "title": "DIN EN 1991-1-4 with German National Annex", "notes": ""},
    {"key": "ASCE7-22/US", "title": "ASCE 7-22 Chapters 26 to 30", "notes": ""},
]


def register(code: WindCode) -> None:
    _REGISTRY[code.key] = code


for _annex in ANNEXES.values():
    register(EN1991_1_4(_annex))


def get_code(key: str) -> WindCode:
    if key not in _REGISTRY:
        raise KeyError("unknown wind code %r; available: %s" % (key, ", ".join(sorted(_REGISTRY))))
    return _REGISTRY[key]


def available() -> List[WindCode]:
    return list(_REGISTRY.values())
