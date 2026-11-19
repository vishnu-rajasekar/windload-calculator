"""Infer site wind inputs from coordinates, using free public data.

For a point (lat, lon) this returns, each with its source and a plain note:
  altitude_m        ground height above sea level
  terrain_category  EN 1991-1-4 Table 4.1 category for each 30 degree upwind sector
  terrain_uk        sea / country / town for each sector (UK National Annex terms)
  shore_km          distance upwind to the sea for each sector
  town_km           distance upwind across built-up land for each sector
plus checks: whether hills nearby may need an orography factor, and whether a built-up
sector could be category IV (WorldCover cannot see building heights).

These are first estimates for an engineer to confirm, not survey results. The user can
override any of them.

Method (docs/SITE_INFERENCE.md has the detail):
  - land cover is sampled in each 30 degree wedge, in rings 0-250, 250-500, 500-1000 and
    1000-2000 m. Each class has a typical roughness length z0; a ring's z0 is the log-average.
  - the sector category follows EN 1991-1-4 Annex A.2: the smoother category is used if it
    lies within 1 km upwind (within 2 km for category 0, the sea).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import zipfile
from typing import Dict, List, Optional, Tuple

import httpx
import numpy as np

from ..codes.base import SECTORS
from ..values import Issue, Value
from .sources import (
    NE_LAND_URL,
    OPEN_METEO_ELEVATION,
    SOURCES,
    USER_AGENT,
    WORLDCOVER_URL,
    cache_dir,
)

INFER_VERSION = "site-infer/0.1.0"
EARTH_R = 6371008.8

# ESA WorldCover class -> (name, typical roughness length z0 in m)
WORLDCOVER = {
    0: ("no data (open sea)", 0.0003),
    10: ("tree cover", 0.5),
    20: ("shrubland", 0.1),
    30: ("grassland", 0.03),
    40: ("cropland", 0.05),
    50: ("built-up", 0.5),
    60: ("bare / sparse vegetation", 0.01),
    70: ("snow and ice", 0.003),
    80: ("permanent water", 0.0003),
    90: ("herbaceous wetland", 0.03),
    95: ("mangroves", 0.5),
    100: ("moss and lichen", 0.01),
}
WATER = (0, 80)
BUILT = 50
# Category boundaries: geometric means between neighbouring Table 4.1 z0 values.
CAT_LIMITS = [(math.sqrt(0.003 * 0.01), "0"), (math.sqrt(0.01 * 0.05), "I"),
              (math.sqrt(0.05 * 0.3), "II"), (math.sqrt(0.3 * 1.0), "III"), (float("inf"), "IV")]
ORDER = ["0", "I", "II", "III", "IV"]
RINGS = [(25.0, 250.0), (250.0, 500.0), (500.0, 1000.0), (1000.0, 2000.0)]
TOWN_MAX_KM = 20.0
SHORE_MAX_KM = 100.0


# ------------------------------------------------------------------ geometry on the sphere


def offset(lat: float, lon: float, bearing_deg: float, dist_m: float) -> Tuple[float, float]:
    """Point at a distance along a compass bearing (small distances: local flat earth)."""
    b = math.radians(bearing_deg)
    dlat = dist_m * math.cos(b) / EARTH_R
    dlon = dist_m * math.sin(b) / (EARTH_R * math.cos(math.radians(lat)))
    return lat + math.degrees(dlat), lon + math.degrees(dlon)


def wedge_points(lat: float, lon: float, sector: int, r0: float, r1: float, step: float = 20.0
                 ) -> List[Tuple[float, float]]:
    """Sample points in the wedge of a 30 degree sector between two radii. Spacing ~step m."""
    pts = []
    centre = sector * 30.0
    r = r0 + step / 2
    while r < r1:
        n_ang = max(3, int(math.radians(30.0) * r / step))
        for i in range(n_ang):
            a = centre - 15.0 + 30.0 * (i + 0.5) / n_ang
            pts.append(offset(lat, lon, a, r))
        r += step
    return pts


def category_of(z0: float) -> str:
    for limit, cat in CAT_LIMITS:
        if z0 < limit:
            return cat
    return "IV"


# ------------------------------------------------------------------ elevation


def elevations(points: List[Tuple[float, float]], client: httpx.Client) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(0, len(points), 100):
        chunk = points[i:i + 100]
        r = client.get(OPEN_METEO_ELEVATION, params={
            "latitude": ",".join("%.6f" % p[0] for p in chunk),
            "longitude": ",".join("%.6f" % p[1] for p in chunk)})
        r.raise_for_status()
        out.extend(r.json()["elevation"])
    return out


# ------------------------------------------------------------------ land cover


def _tile_name(lat: float, lon: float) -> str:
    la = int(math.floor(lat / 3.0) * 3)
    lo = int(math.floor(lon / 3.0) * 3)
    return "%s%02d%s%03d" % ("N" if la >= 0 else "S", abs(la), "E" if lo >= 0 else "W", abs(lo))


def sample_landcover(points: List[Tuple[float, float]], decimate: int = 1) -> np.ndarray:
    """WorldCover class at each point. Reads only the needed window of each 3x3 degree tile
    over HTTP (cloud-optimised GeoTIFF). decimate > 1 reads a coarser overview."""
    import rasterio
    from rasterio.windows import from_bounds

    pts = np.asarray(points, dtype=float)
    out = np.zeros(len(pts), dtype=np.int16)
    tiles: Dict[str, List[int]] = {}
    for i, (la, lo) in enumerate(pts):
        tiles.setdefault(_tile_name(la, lo), []).append(i)
    env = rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
                       GDAL_HTTP_USERAGENT=USER_AGENT)
    with env:
        for tile, idx in tiles.items():
            sub = pts[idx]
            try:
                src = rasterio.open("/vsicurl/" + WORLDCOVER_URL.format(tile=tile))
            except rasterio.errors.RasterioIOError:
                out[idx] = 0  # no tile: open ocean
                continue
            with src:
                pad = 0.001
                s, n = sub[:, 0].min() - pad, sub[:, 0].max() + pad
                w, e = sub[:, 1].min() - pad, sub[:, 1].max() + pad
                win = from_bounds(w, s, e, n, src.transform).round_offsets().round_lengths()
                win = win.intersection(rasterio.windows.Window(0, 0, src.width, src.height))
                shape = (max(1, int(win.height // decimate)), max(1, int(win.width // decimate)))
                data = src.read(1, window=win, out_shape=shape)
                t = src.window_transform(win)
                sx = win.width / shape[1]
                sy = win.height / shape[0]
                cols = ((sub[:, 1] - t.c) / t.a / sx).astype(int).clip(0, shape[1] - 1)
                rows = ((sub[:, 0] - t.f) / t.e / sy).astype(int).clip(0, shape[0] - 1)
                out[idx] = data[rows, cols]
    return out


# ------------------------------------------------------------------ coast


_LAND = None


def _land_parts():
    """Natural Earth 1:10m land polygons (downloaded once, cached) as a spatial index."""
    global _LAND
    if _LAND is not None:
        return _LAND
    import io

    import shapefile
    from shapely import STRtree
    from shapely.geometry import shape

    path = os.path.join(cache_dir(), "ne_10m_land.zip")
    if not os.path.exists(path):
        with httpx.Client(timeout=60, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as c:
            r = c.get(NE_LAND_URL)
            r.raise_for_status()
            with open(path, "wb") as f:
                f.write(r.content)
    with zipfile.ZipFile(path) as z:
        stem = [n for n in z.namelist() if n.endswith(".shp")][0][:-4]
        rdr = shapefile.Reader(shp=io.BytesIO(z.read(stem + ".shp")), dbf=io.BytesIO(z.read(stem + ".dbf")),
                               shx=io.BytesIO(z.read(stem + ".shx")))
        parts = [shape(s.__geo_interface__) for s in rdr.shapes()]
    _LAND = (parts, STRtree(parts))
    return _LAND


def local_land(lat: float, lon: float, pad_km: float):
    """Land within pad_km of the point, as one shapely geometry."""
    from shapely.geometry import box
    from shapely.ops import unary_union

    parts, tree = _land_parts()
    dlat = pad_km / 111.0
    dlon = dlat / max(0.05, math.cos(math.radians(lat)))
    bb = box(lon - dlon, lat - dlat, lon + dlon, lat + dlat)
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        hits = [parts[i].intersection(bb) for i in tree.query(bb)]
        return unary_union(hits) if hits else bb.difference(bb)


def shore_distances(lat: float, lon: float) -> Tuple[List[float], bool]:
    """Distance (km) upwind along each sector to the first point at sea, up to SHORE_MAX_KM.
    Three rays per sector (centre and +-10 degrees); the shortest is kept. Also whether the
    site itself is on land in the coastline data."""
    import shapely

    local = local_land(lat, lon, SHORE_MAX_KM * 1.05)
    on_land = bool(shapely.contains_xy(local, lon, lat))
    out = []
    step = 0.25
    radii = np.arange(step, SHORE_MAX_KM + 1e-9, step)
    for s in range(SECTORS):
        best = SHORE_MAX_KM
        for da in (-10.0, 0.0, 10.0):
            pts = [offset(lat, lon, s * 30.0 + da, r * 1000) for r in radii]
            inside = shapely.contains_xy(local, [p[1] for p in pts], [p[0] for p in pts])
            sea = np.where(~inside)[0]
            if len(sea):
                best = min(best, float(radii[sea[0]]))
        out.append(round(best, 2))
    return out, on_land


# ------------------------------------------------------------------ main entry


def _cache_key(lat: float, lon: float) -> str:
    return hashlib.sha1(("%s|%.5f|%.5f" % (INFER_VERSION, lat, lon)).encode()).hexdigest()[:16]


def infer_site(lat: float, lon: float, use_cache: bool = True) -> Dict:
    path = os.path.join(cache_dir(), "site-%s.json" % _cache_key(lat, lon))
    if use_cache and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    issues: List[Issue] = []
    values: Dict[str, Value] = {}
    detail: Dict = {"lat": lat, "lon": lon, "version": INFER_VERSION, "sources": SOURCES}

    with httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT}) as client:
        # --- altitude and a quick orography screen
        ring = [(lat, lon)] + [offset(lat, lon, s * 30.0, r) for r in (500.0, 1000.0, 2000.0)
                               for s in range(SECTORS)]
        try:
            el = elevations(ring, client)
            alt = el[0]
            values["altitude_m"] = Value(round(alt, 1), "m", "inferred", SOURCES["elevation"]["name"])
            slopes = []
            for k, r in enumerate((500.0, 1000.0, 2000.0)):
                for s in range(SECTORS):
                    z = el[1 + k * SECTORS + s]
                    slopes.append(((alt - z) / r, s, r))
            worst = max(slopes, key=lambda t: abs(t[0]))
            detail["orography"] = {"max_slope": round(worst[0], 4), "sector_deg": worst[1] * 30,
                                   "distance_m": worst[2]}
            if abs(worst[0]) > 0.05:
                issues.append(Issue(
                    "check", "Ground changes by %.0f m within %.0f m (sector %03d). Hills or escarpments may "
                    "raise wind speed: check the orography factor co (EN 1991-1-4 4.3.3, Annex A.3)."
                    % (abs(worst[0]) * worst[2], worst[2], worst[1] * 30), "EN 1991-1-4 A.3"))
        except (httpx.HTTPError, KeyError, ValueError) as err:
            values["altitude_m"] = Value(None, "m", "missing", "elevation service failed: %s" % err)

    # --- land cover by sector and ring
    try:
        pts, owner = [], []
        for s in range(SECTORS):
            for ri, (r0, r1) in enumerate(RINGS):
                p = wedge_points(lat, lon, s, r0, r1, step=20.0 if r1 <= 500 else 40.0)
                pts.extend(p)
                owner.extend([(s, ri)] * len(p))
        classes = sample_landcover(pts)
        try:
            import shapely

            land = local_land(lat, lon, 3.0)
            on_land = shapely.contains_xy(land, [p[1] for p in pts], [p[0] for p in pts])
        except Exception:  # coastline unavailable: treat all water as sea, the onerous side
            on_land = np.zeros(len(pts), dtype=bool)
            issues.append(Issue("check", "Coastline data unavailable; all water treated as sea (category 0)."))
        z0 = np.array([WORLDCOVER.get(int(c), ("?", 0.05))[1] for c in classes])
        water = np.isin(classes, WATER)
        z0 = np.where(water & on_land, 0.01, z0)  # inland water: category I (lakes)
        built = classes == BUILT
        owner_arr = np.array(owner)
        cats, terrain_uk, sector_detail = [], [], []
        for s in range(SECTORS):
            ring_cats, ring_info = [], []
            for ri in range(len(RINGS)):
                m = (owner_arr[:, 0] == s) & (owner_arr[:, 1] == ri)
                z0_eff = float(np.exp(np.mean(np.log(z0[m]))))
                frac = {WORLDCOVER[c][0]: round(float(np.mean(classes[m] == c)), 3)
                        for c in np.unique(classes[m]) if int(c) in WORLDCOVER}
                ring_cats.append(category_of(z0_eff))
                ring_info.append({"ring_m": list(RINGS[ri]), "z0_eff": round(z0_eff, 4),
                                  "category": ring_cats[-1], "cover": frac,
                                  "built": round(float(np.mean(built[m])), 3),
                                  "water": round(float(np.mean(water[m])), 3)})
            # Annex A.2: smoother category within 1 km upwind governs; the sea within 2 km.
            near = ring_cats[:3]
            cat = min(near, key=ORDER.index)
            if ring_cats[3] == "0":
                cat = "0"
            cats.append(cat)
            near_built = np.mean([ri["built"] for ri in ring_info[:3]])
            near_water = ring_info[0]["water"]
            terrain_uk.append("sea" if near_water > 0.5 else "town" if near_built >= 0.5 else "country")
            sector_detail.append({"sector_deg": s * 30, "category": cat, "rings": ring_info})
        detail["sectors"] = sector_detail
        values["terrain_category"] = Value(cats, "", "inferred", "%s; EN 1991-1-4 Table 4.1 and Annex A.2"
                                           % SOURCES["landcover"]["name"])
        values["terrain_uk"] = Value(terrain_uk, "", "inferred", SOURCES["landcover"]["name"])
        smoother = [sd["sector_deg"] for c, sd in zip(cats, sector_detail)
                    if ORDER.index(c) < ORDER.index(sd["rings"][0]["category"])]
        if smoother:
            issues.append(Issue("check", "Sectors %s are smoother than the land right next to the site, because "
                                "water or open land lies within 1 km upwind (Annex A.2 smoother-upwind rule). "
                                "Check whether that strip is wide enough to matter; a narrow river may not be."
                                % ", ".join("%03d" % d for d in smoother), "EN 1991-1-4 A.2"))
        if any(c == "III" and sd["rings"][0]["built"] > 0.5 for c, sd in zip(cats, sector_detail)):
            issues.append(Issue("check", "Built-up sectors are inferred as category III. Land cover cannot "
                                "see building heights: use IV where at least 15% of the area is built with an "
                                "average height above 15 m (Table 4.1). IV is less onerous, so III is the safe side."))
        # Town distance along each sector, coarse (about 80 m pixels) out to 20 km
        town = []
        for s in range(SECTORS):
            steps = np.arange(0.25, TOWN_MAX_KM + 1e-9, 0.25)
            ray = [offset(lat, lon, s * 30.0, r * 1000) for r in steps]
            cls = sample_landcover(ray, decimate=8)
            run = 0.0
            for r, c in zip(steps, cls):
                if c != BUILT and c not in (10,):  # trees inside towns do not end the town
                    break
                run = float(r)
            town.append(round(run, 2))
        values["town_km"] = Value(town, "km", "inferred", "%s, along each sector centre line"
                                  % SOURCES["landcover"]["name"])
    except Exception as err:  # network or tile failure: say so, never guess
        for k in ("terrain_category", "terrain_uk", "town_km"):
            values[k] = Value(None, "", "missing", "land cover read failed: %s" % err)

    try:
        shore, on_land = shore_distances(lat, lon)
        values["shore_km"] = Value(shore, "km", "inferred", "%s; %g km means at least that far"
                                   % (SOURCES["coast"]["name"], SHORE_MAX_KM))
        if not on_land:
            issues.append(Issue("check", "The point is at sea in the coastline data (good to about 1 km)."))
    except Exception as err:
        values["shore_km"] = Value(None, "km", "missing", "coastline read failed: %s" % err)

    result = {"values": {k: v.to_dict() for k, v in values.items()},
              "issues": [i.to_dict() for i in issues], "detail": detail}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f)
    return result
