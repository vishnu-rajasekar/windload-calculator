"""Where data files live. Environment variables override the defaults (the tests use them)."""

from __future__ import annotations

import os


def data_dir() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "..", "data"))


def licensed_dir() -> str:
    """Data copied from licensed standards, for your own use. Ignored by git."""
    return os.environ.get("WINDCALC_LICENSED_DIR", os.path.join(data_dir(), "licensed"))


def open_maps_dir() -> str:
    """Map layers whose licence allows sharing. Kept in git."""
    return os.environ.get("WINDCALC_MAPS_DIR", os.path.join(data_dir(), "maps"))
