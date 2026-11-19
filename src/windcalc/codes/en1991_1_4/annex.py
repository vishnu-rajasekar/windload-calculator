"""Nationally determined parameters for EN 1991-1-4, one object per national annex.

The main text of EN 1991-1-4 leaves some values to each country (its national annex). An
`Annex` holds those values. "CEN" is the set of values the standard itself recommends.

Numbers from national annexes that are drawn as charts (for example the UK exposure factor
charts, Figures NA.7 and NA.8) are not shipped: they belong to the licensed standard. A user
with a licence can digitise them into data/licensed/ (ignored by git) and the annex reads them.
Until then those results are reported as missing, never guessed.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# EN 1991-1-4 Table 4.1: terrain category -> (z0 m, zmin m). zmax = 200 m.
TERRAIN_CEN: Dict[str, Tuple[float, float]] = {
    "0": (0.003, 1.0),
    "I": (0.01, 1.0),
    "II": (0.05, 2.0),
    "III": (0.3, 5.0),
    "IV": (1.0, 10.0),
}
TERRAIN_ORDER = ["0", "I", "II", "III", "IV"]  # smoothest first

# EN 1991-1-4 Table 7.1 (recommended values), vertical walls of rectangular plan buildings.
# h/d -> zone -> (cpe10, cpe1)
WALLS_CEN: List[Tuple[float, Dict[str, Tuple[float, float]]]] = [
    (0.25, {"A": (-1.2, -1.4), "B": (-0.8, -1.1), "C": (-0.5, -0.5), "D": (0.7, 1.0), "E": (-0.3, -0.3)}),
    (1.0, {"A": (-1.2, -1.4), "B": (-0.8, -1.1), "C": (-0.5, -0.5), "D": (0.8, 1.0), "E": (-0.5, -0.5)}),
    (5.0, {"A": (-1.2, -1.4), "B": (-0.8, -1.1), "C": (-0.5, -0.5), "D": (0.8, 1.0), "E": (-0.7, -0.7)}),
]

# EN 1991-1-4 Table 7.2 (recommended values), flat roofs. hp/h -> zone -> list of (cpe10, cpe1).
# Zone I has two values: both signs must be considered (Table 7.2 NOTE 5... "+0.2 and -0.2").
ROOF_CEN: List[Tuple[float, Dict[str, List[Tuple[float, float]]]]] = [
    (0.0, {"F": [(-1.8, -2.5)], "G": [(-1.2, -2.0)], "H": [(-0.7, -1.2)], "I": [(0.2, 0.2), (-0.2, -0.2)]}),
    (0.025, {"F": [(-1.6, -2.2)], "G": [(-1.1, -1.8)], "H": [(-0.7, -1.2)], "I": [(0.2, 0.2), (-0.2, -0.2)]}),
    (0.05, {"F": [(-1.4, -2.0)], "G": [(-0.9, -1.6)], "H": [(-0.7, -1.2)], "I": [(0.2, 0.2), (-0.2, -0.2)]}),
    (0.10, {"F": [(-1.2, -1.8)], "G": [(-0.8, -1.4)], "H": [(-0.7, -1.2)], "I": [(0.2, 0.2), (-0.2, -0.2)]}),
]

# UK NA Table NA.1 directional factor by 30 degree sector (0 = wind from north). These match
# the BS 6399-2 direction factors the NA adopted. Check them against your licensed copy.
CDIR_UK = [0.78, 0.73, 0.73, 0.74, 0.73, 0.80, 0.85, 0.93, 1.00, 0.99, 0.91, 0.82]


@dataclass
class Annex:
    code: str  # "CEN", "UK", ...
    title: str
    rho: float  # air density, kg/m3
    k_prob: float = 0.2  # cprob shape parameter K, 4.2(2)P NOTE 4
    n_prob: float = 0.5  # cprob exponent n
    k_i: float = 1.0  # turbulence factor kI, 4.4(1) NOTE 2
    method: str = "cen"  # "cen": Expressions 4.3-4.8; "uk": vb,map, calt and Figures NA.7/NA.8
    terrain: Dict[str, Tuple[float, float]] = field(default_factory=lambda: dict(TERRAIN_CEN))
    walls: list = field(default_factory=lambda: list(WALLS_CEN))
    roof: list = field(default_factory=lambda: list(ROOF_CEN))
    cdir_default: Optional[List[float]] = None  # None = 1.0 in all directions
    cpe_tables_checked: bool = True  # False: tables are the CEN values pending a check
    status: str = "complete"
    notes: str = ""
    licensed_file: str = ""  # charts the user digitises from their licensed copy


CEN = Annex(
    code="CEN",
    title="EN 1991-1-4:2005+A1:2010, recommended values",
    rho=1.25,
    notes="Recommended values of the main text. Use only where no national annex applies, or to "
    "compare. The basic wind velocity vb,0 always comes from a national annex map.",
)

UK = Annex(
    code="UK",
    title="BS EN 1991-1-4 with UK National Annex",
    rho=1.226,
    method="uk",
    cdir_default=CDIR_UK,
    cpe_tables_checked=False,
    status="partial",
    licensed_file="uk_na_exposure.json",
    notes="Basic wind velocity from vb,map with the altitude factor, qb = 0.613 vb^2, Table NA.1 "
    "directional factors. Exposure factors ce(z) and town correction ce,T come from Figures NA.7 "
    "and NA.8, which are charts in the licensed NA: digitise them into data/licensed/"
    "uk_na_exposure.json to complete the chain. Pressure coefficients use EN Tables 7.1 and 7.2 "
    "until checked against the NA.",
)

ANNEXES = {a.code: a for a in (CEN, UK)}


# ------------------------------------------------------------------ licensed chart data


def licensed_dir() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    default = os.path.normpath(os.path.join(here, "..", "..", "..", "..", "data", "licensed"))
    return os.environ.get("WINDCALC_LICENSED_DIR", default)


def load_licensed(name: str) -> Optional[dict]:
    path = os.path.join(licensed_dir(), name)
    if not name or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def chart_lookup(chart: dict, z: float, x: float) -> float:
    """Bilinear lookup in a digitised chart: rows by height z (log scale), columns by distance x.
    Values outside the chart are clamped to its edges."""
    zs, xs, vals = chart["z"], chart["x"], chart["values"]
    lz = math.log(max(z, zs[0]))
    lzs = [math.log(v) for v in zs]

    def at_row(r: int) -> float:
        row = vals[r]
        if x <= xs[0]:
            return row[0]
        if x >= xs[-1]:
            return row[-1]
        for j in range(1, len(xs)):
            if x <= xs[j]:
                t = (x - xs[j - 1]) / (xs[j] - xs[j - 1])
                return row[j - 1] + t * (row[j] - row[j - 1])
        return row[-1]

    if lz >= lzs[-1]:
        return at_row(len(zs) - 1)
    for i in range(1, len(zs)):
        if lz <= lzs[i]:
            t = (lz - lzs[i - 1]) / (lzs[i] - lzs[i - 1])
            return at_row(i - 1) + t * (at_row(i) - at_row(i - 1))
    return at_row(len(zs) - 1)
