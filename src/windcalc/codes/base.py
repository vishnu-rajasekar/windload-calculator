"""What every wind code module provides, so codes can be swapped and chosen by the user.

A code module (EN 1991-1-4 with a national annex, later IS 875-3, ASCE 7 ...) does three things:

1. `parameters()`   declares the inputs it needs. The web app builds its forms from this list,
                    so a new code brings its own fields without changes to the app.
2. `profile()`      wind speed, turbulence and peak velocity pressure up a height, with a
                    derivation that reads like a hand calculation.
3. `block_zones()`  zone layout and pressures on a rectangular block for each wind direction.

Everything shared (site data, massing, zone polygons, the envelope over directions) lives
outside the code modules and never assumes a particular code.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from ..massing import Block
from ..values import Derivation, Issue, Step, Value

SECTORS = 12  # 30 degree sectors, centred on 0, 30, ... 330 degrees (wind blowing FROM)


@dataclass
class Param:
    key: str
    label: str
    symbol: str = ""
    unit: str = ""
    kind: str = "number"  # number | choice | bool | sectors
    default: Any = None
    choices: List[str] = field(default_factory=list)
    group: str = "Parameters"
    help: str = ""
    inferable: bool = False  # site inference can fill it

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ProfileResult:
    heights: List[float]
    vm: List[Optional[float]]  # mean wind velocity, m/s
    iv: List[Optional[float]]  # turbulence intensity, -
    qp: List[Optional[float]]  # peak velocity pressure, Pa
    derivation: Derivation
    direction_deg: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "heights": self.heights, "vm": self.vm, "iv": self.iv, "qp": self.qp,
            "direction_deg": self.direction_deg,
            "steps": [s.to_dict() for s in self.derivation.steps],
            "issues": [i.to_dict() for i in self.derivation.issues],
        }


@dataclass
class Zone:
    """One code zone on one surface for one wind direction.

    Wall zones use face coordinates: u along the face (left to right seen from outside), v up
    from the base. Roof zones use roof coordinates: u along face F1, v inward from face F1.
    """

    surface: str  # F1..F4 or R
    zone: str  # code zone letter, e.g. A..E, F..I
    u0: float
    u1: float
    v0: float
    v1: float
    ze: float  # reference height, m above the base
    q: Optional[float]  # velocity pressure used for this zone, Pa
    cpe10: List[float]
    cpe1: List[float]
    cpe: List[float]  # for the element loaded area
    cpi: List[float]
    w_max: Optional[float]  # most positive net pressure (towards the surface), Pa
    w_min: Optional[float]  # most negative net pressure (away from the surface), Pa
    label: str = ""
    zi: Optional[float] = None  # reference height for internal pressure, m above the base
    qi: Optional[float] = None  # velocity pressure at zi, Pa

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DirectionResult:
    index: int  # windward face index (wind hits face F{index+1} head on)
    wind_from_deg: float  # compass bearing the wind blows from
    windward: str
    b: float  # crosswind dimension
    d: float  # alongwind dimension
    zones: List[Zone]
    derivation: Derivation


@dataclass
class ZoneOptions:
    element_area_m2: float = 1.0
    cpi: Sequence[float] = (0.2, -0.3)
    strip_height_m: Optional[float] = None  # windward-wall strips when h > 2b


class WindCode(ABC):
    id: str = ""
    annex: str = ""
    title: str = ""
    status: str = "complete"  # complete | partial
    notes: str = ""

    @property
    def key(self) -> str:
        return "%s/%s" % (self.id, self.annex)

    def describe(self) -> Dict[str, Any]:
        return {"key": self.key, "id": self.id, "annex": self.annex, "title": self.title,
                "status": self.status, "notes": self.notes,
                "parameters": [p.to_dict() for p in self.parameters()]}

    @abstractmethod
    def parameters(self) -> List[Param]: ...

    @abstractmethod
    def profile(self, site: Dict[str, Value], heights: Sequence[float],
                wind_from_deg: Optional[float] = None) -> ProfileResult: ...

    @abstractmethod
    def block_zones(self, block: Block, site: Dict[str, Value], options: ZoneOptions,
                    north_deg: float = 90.0) -> List[DirectionResult]: ...


# ------------------------------------------------------------------ shared helpers


def bearing(vx: float, vy: float, north_deg: float = 90.0) -> float:
    """Compass bearing (clockwise from north) of a plan vector. north_deg: angle of north
    measured anticlockwise from +x; 90 means +y is north, as in Multitude and Rhino by default."""
    ang = math.degrees(math.atan2(vy, vx))
    return (north_deg - ang) % 360.0


def sector_values(v: Optional[Value]) -> Optional[List[Any]]:
    if v is None or v.missing:
        return None
    if isinstance(v.value, (list, tuple)):
        if len(v.value) != SECTORS:
            raise ValueError("sector list needs %d values" % SECTORS)
        return list(v.value)
    return [v.value] * SECTORS


def sectors_near(wind_from_deg: float, half_width_deg: float = 45.0) -> List[int]:
    """Sectors whose centre lies within +-half_width of the direction. A wind direction applied to
    a building face covers +-45 degrees, so every sector it spans is considered."""
    out = []
    for s in range(SECTORS):
        diff = abs((s * 30.0 - wind_from_deg + 180.0) % 360.0 - 180.0)
        if diff <= half_width_deg + 1e-9:
            out.append(s)
    return out


def value_or_missing(site: Dict[str, Value], key: str, d: Derivation, label: str, unit: str = ""
                     ) -> Optional[Any]:
    v = site.get(key)
    if v is None or v.missing:
        d.issue("missing", "%s is needed and has not been given." % label)
        return None
    return v.value


def interp(x: float, xs: Sequence[float], ys: Sequence[float]) -> float:
    """Linear interpolation, clamped to the end values. xs ascending."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for i in range(1, len(xs)):
        if x <= xs[i]:
            t = (x - xs[i - 1]) / (xs[i] - xs[i - 1])
            return ys[i - 1] + t * (ys[i] - ys[i - 1])
    return ys[-1]


def area_cpe(cpe1: float, cpe10: float, area: float) -> float:
    """EN 1991-1-4 Figure 7.2 / 7.2.1 NOTE 2 recommended rule (used by many codes)."""
    if area <= 1.0:
        return cpe1
    if area >= 10.0:
        return cpe10
    return cpe1 - (cpe1 - cpe10) * math.log10(area)


__all__ = ["Param", "ProfileResult", "Zone", "DirectionResult", "ZoneOptions", "WindCode", "Step",
           "Issue", "bearing", "sector_values", "sectors_near", "interp", "area_cpe", "SECTORS"]
