"""HTTP API: the one door every client uses (web app, Rhino, CurtainWallFrameSizer, notebooks).

Run:  uv run uvicorn windcalc.api.app:app --port 8010
The calculation lives in the core package; this file only checks requests and calls it.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .. import METHOD_VERSION, __version__
from ..codes import PLANNED, available, get_code
from ..codes.base import ZoneOptions
from ..massing import Edit, Mass
from ..study import panel_pressure, run_study
from ..values import SOURCES, Value

app = FastAPI(title="windcalc", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)


class ValueIn(BaseModel):
    value: Any = None
    unit: str = ""
    source: Literal[SOURCES] = "stated"  # type: ignore[valid-type]
    note: str = ""


class SiteIn(BaseModel):
    code: str = "EN1991-1-4/CEN"
    values: Dict[str, ValueIn] = {}


class ProfileIn(SiteIn):
    height_m: float = Field(10.0, gt=0, le=400)
    points: int = Field(16, ge=2, le=200)
    wind_from_deg: Optional[float] = Field(None, ge=0, lt=360)


class MassIn(BaseModel):
    """Multitude's Mass contract."""

    id: str
    role: str = "manual"
    footprint: List[List[List[float]]]
    base_m: float = 0.0
    floors: int = 1
    height_m: float = Field(..., gt=0)
    locked: bool = False
    created_by: str = "import"
    solid: Optional[Dict[str, Any]] = None


class EditIn(BaseModel):
    id: str
    kind: str
    targets: List[str] = []
    params: Dict[str, Any] = {}
    note: str = ""
    enabled: bool = True


class StudyIn(SiteIn):
    masses: List[MassIn]
    edits: List[EditIn] = []
    element_area_m2: float = Field(1.0, gt=0)
    cpi: List[float] = [0.2, -0.3]
    strip_height_m: Optional[float] = Field(None, gt=0)
    north_deg: float = 90.0
    parapet_m: float = Field(0.0, ge=0)
    floor_to_floor: float = Field(3.0, gt=0)


class PanelIn(BaseModel):
    id: str
    mass_id: str
    surface: str
    u0: float
    u1: float
    v0: float
    v1: float


class PanelsIn(StudyIn):
    panels: List[PanelIn]


class InferIn(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)


def _site(values: Dict[str, ValueIn]) -> Dict[str, Value]:
    return {k: Value(v.value, v.unit, v.source, v.note) for k, v in values.items()}


def _code(key: str):
    try:
        return get_code(key)
    except KeyError as err:
        raise HTTPException(404, str(err)) from None


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"ok": True, "version": __version__, "method_version": METHOD_VERSION}


@app.get("/api/codes")
def codes() -> Dict[str, Any]:
    return {"available": [c.describe() for c in available()], "planned": PLANNED}


@app.post("/api/profile")
def profile(req: ProfileIn) -> Dict[str, Any]:
    code = _code(req.code)
    n = req.points
    heights = [round(req.height_m * i / (n - 1), 4) for i in range(n)]
    return code.profile(_site(req.values), heights, req.wind_from_deg).to_dict()


def _study(req: StudyIn) -> Dict[str, Any]:
    _code(req.code)
    masses = [Mass.from_dict(m.model_dump()) for m in req.masses]
    edits = [Edit(**e.model_dump()) for e in req.edits]
    opts = ZoneOptions(req.element_area_m2, tuple(req.cpi), req.strip_height_m)
    t = time.perf_counter()
    out = run_study(req.code, _site(req.values), masses, edits, opts, req.north_deg, req.parapet_m,
                    req.floor_to_floor)
    out["runtime_ms"] = round((time.perf_counter() - t) * 1000, 2)
    return out


@app.post("/api/study")
def study(req: StudyIn) -> Dict[str, Any]:
    return _study(req)


@app.post("/api/panels")
def panels(req: PanelsIn) -> Dict[str, Any]:
    """Governing pressures for a list of facade panels. The call CurtainWallFrameSizer makes."""
    s = _study(req)
    rows = [{"id": p.id, **panel_pressure(s, p.mass_id, p.surface, p.u0, p.u1, p.v0, p.v1)} for p in req.panels]
    return {"schema": "windcalc.panels/0.1", "input_hash": s["input_hash"], "code": s["code"],
            "units": s["units"], "sign": s["sign"], "panels": rows, "issues": s["issues"]}


@app.post("/api/site/infer")
def site_infer(req: InferIn) -> Dict[str, Any]:
    try:
        from ..site.infer import infer_site
    except ImportError as err:
        raise HTTPException(501, "site inference needs: pip install windcalc[site] (%s)" % err) from None
    return infer_site(req.lat, req.lon)


@app.get("/api/geocode/search")
def geocode_search(q: str) -> List[Dict[str, Any]]:
    from ..site.geocode import search

    return search(q)


@app.get("/api/geocode/reverse")
def geocode_reverse(lat: float, lon: float) -> Dict[str, Any]:
    from ..site.geocode import reverse

    return reverse(lat, lon)
