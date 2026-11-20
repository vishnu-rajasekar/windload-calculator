"""HTTP API: the one door every client uses (web app, Rhino, CurtainWallFrameSizer, notebooks).

Run:  uv run uvicorn windcalc.api.app:app --port 8010
The calculation lives in the core package; this file only checks requests and calls it.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from .. import METHOD_VERSION, __version__, coverage
from ..codes import PLANNED, available, get_code
from ..codes.base import ZoneOptions
from ..massing import Edit, Mass
from ..study import panel_pressure, run_study
from ..values import SOURCES, Value

# The site extras (httpx, numpy, rasterio, shapely, pyproj) are imported once here, not inside request
# handlers: two requests importing numpy at the same moment break it for the life of the process.
try:
    from ..site import auto_maps, countries, geocode, infer, maps
    SITE_ERROR = ""
except ImportError as _err:
    auto_maps = countries = geocode = infer = maps = None  # type: ignore[assignment]
    SITE_ERROR = "this needs the site extras: pip install windcalc[site] (%s)" % _err


def _need(module):
    if module is None:
        raise HTTPException(501, SITE_ERROR)
    return module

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


class MapLookupIn(InferIn):
    code: str = "EN1991-1-4/CEN"


class MapImportIn(BaseModel):
    layer: Dict[str, Any]  # GeoJSON FeatureCollection, for example exported from QGIS
    meta: Dict[str, Any] = {}  # merged over the file's own "windcalc" block
    folder: Literal["licensed", "open"] = "licensed"
    replace: bool = False


def _site(values: Dict[str, ValueIn]) -> Dict[str, Value]:
    return {k: Value(v.value, v.unit, v.source, v.note) for k, v in values.items()}


def _code(key: str):
    try:
        return get_code(key)
    except KeyError as err:
        raise HTTPException(404, str(err)) from None


ROOT_PAGE = """<!doctype html><meta charset="utf-8"><title>windcalc API</title>
<body style="font:15px system-ui;margin:40px;max-width:560px;line-height:1.5">
<h1 style="font-size:20px">windcalc API</h1>
<p>This is the calculation service. It has no pages of its own.</p>
<p>The app runs separately: <code>cd web && npm run dev</code>, then open
<a href="http://127.0.0.1:5180">http://127.0.0.1:5180</a>.</p>
<p>API reference: <a href="/docs">/docs</a>. Health check: <a href="/api/health">/api/health</a>.</p>
</body>"""


@app.get("/", include_in_schema=False, response_class=HTMLResponse)
def root() -> str:
    return ROOT_PAGE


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
    return _need(infer).infer_site(req.lat, req.lon)


def _maps():
    """The map layer module, after the automatic layers (France, Germany) are made. Needs the site extras."""
    failed = [{"file": pid, "errors": [why]} for pid, why in _need(auto_maps).ensure().items() if why]
    return _need(maps), failed


@app.get("/api/maps")
def maps_list() -> Dict[str, Any]:
    """Map layers on this machine (wind today; seismic and snow use the same format)."""
    m, failed = _maps()
    layers, problems = m.load_layers()
    return {"layers": [x.describe() for x in layers], "problems": failed + problems,
            "folders": {f: m.folder_label(f) for f in m.FOLDERS}}


@app.get("/api/maps/{layer_id}")
def maps_get(layer_id: str) -> Dict[str, Any]:
    layer = _maps()[0].find_layer(layer_id)
    if layer is None:
        raise HTTPException(404, "no map layer %r" % layer_id)
    return layer.doc


@app.delete("/api/maps/{layer_id}")
def maps_delete(layer_id: str) -> Dict[str, Any]:
    m = _maps()[0]
    try:
        if not m.delete_layer(layer_id):
            raise HTTPException(404, "no map layer %r" % layer_id)
    except m.LayerError as err:
        raise HTTPException(400, "; ".join(err.errors)) from None
    return {"deleted": layer_id}


@app.post("/api/maps/lookup")
def maps_lookup(req: MapLookupIn) -> Dict[str, Any]:
    """Inputs read from map layers at a site, for one code form."""
    _code(req.code)
    return _maps()[0].lookup_site(req.code, req.lat, req.lon)


@app.post("/api/maps/import")
def maps_import(req: MapImportIn) -> Dict[str, Any]:
    """Check a layer and save it. Licensed maps go to data/licensed/maps, which git ignores."""
    m = _maps()[0]
    doc = dict(req.layer)
    meta = {**(doc.get("windcalc") or {}), **req.meta, "schema": m.SCHEMA}
    doc["windcalc"] = meta
    problems = []
    known = {c.key: c for c in available()}
    planned = {p["key"] for p in PLANNED}
    for key in meta.get("codes") or []:
        if key in known:
            params = {p.key: p for p in known[key].parameters()}
            p = params.get(meta.get("parameter", ""))
            if p is None or p.kind != "number":
                problems.append("%s has no number input %r (it has: %s)" % (
                    key, meta.get("parameter"), ", ".join(k for k, x in params.items() if x.kind == "number")))
        elif key not in planned:
            problems.append("unknown code %r" % key)
    if problems:
        raise HTTPException(422, "; ".join(problems))
    try:
        layer = m.save_layer(doc, req.folder, req.replace)
    except m.LayerError as err:
        raise HTTPException(422, "; ".join(err.errors)) from None
    return layer.describe()


def _locator():
    """Places a map layer in countries from its geometry, if the site extras are installed."""
    if countries is None:
        return None

    def locate(points):
        try:
            return countries.locate(points)
        except Exception:  # offline: the layer is placed by the codes it serves only
            return []

    return locate


@app.get("/api/coverage")
def coverage_status() -> Dict[str, Any]:
    """What the tool can do in each country: wind code, wind map layers, site data, seismic."""
    layers, _ = _maps()[0].load_layers()
    locate = _locator()
    return coverage.build(layers, {x.id: coverage.layer_countries(x, locate) for x in layers})


@app.get("/api/coverage/countries", response_class=FileResponse)
def coverage_countries():
    """Country outlines (Natural Earth 1:50m, public domain) for the coverage map."""
    try:
        path = _need(countries).geojson_file()
    except Exception as err:
        raise HTTPException(502, "could not download country outlines: %s" % err) from None
    return FileResponse(path, media_type="application/geo+json", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/geocode/search")
def geocode_search(q: str) -> List[Dict[str, Any]]:
    return _need(geocode).search(q)


@app.get("/api/geocode/reverse")
def geocode_reverse(lat: float, lon: float) -> Dict[str, Any]:
    return _need(geocode).reverse(lat, lon)
