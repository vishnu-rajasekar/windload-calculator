"""Country outlines for the coverage map: Natural Earth 1:50m admin 0 countries (public domain).

Downloaded once into .cache/, turned into a small GeoJSON (coordinates rounded to about 100 m)
for the browser, and indexed so a map layer's lines can be placed in countries.
"""

from __future__ import annotations

import io
import json
import os
import zipfile
from typing import Any, Dict, List, Sequence, Tuple

import httpx

from .sources import NE_COUNTRIES_URL, USER_AGENT, cache_dir

# Natural Earth leaves ISO_A2 as -99 for a few countries; these fill the gaps by ADM0_A3.
_ISO_FIX = {"FRA": "FR", "NOR": "NO", "KOS": "XK", "SDS": "SS", "SAH": "EH", "CYN": "CY", "SOL": "SO"}
_DATA: Dict[str, Any] = {}


def _round(coords: Any) -> Any:
    if coords and isinstance(coords[0], (int, float)):
        return [round(coords[0], 3), round(coords[1], 3)]
    return [_round(c) for c in coords]


def _iso2(rec: Dict[str, Any]) -> str:
    for key in ("ISO_A2_EH", "ISO_A2", "WB_A2"):
        v = str(rec.get(key) or "")
        if len(v) == 2 and v.isalpha():
            return v.upper()
    return _ISO_FIX.get(str(rec.get("ADM0_A3") or ""), "")


def _load() -> Dict[str, Any]:
    if _DATA:
        return _DATA
    import shapefile

    cached = os.path.join(cache_dir(), "ne_50m_admin_0_countries.geojson")
    if os.path.exists(cached):
        with open(cached, encoding="utf-8") as f:
            doc = json.load(f)
    else:
        with httpx.Client(timeout=60, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as c:
            r = c.get(NE_COUNTRIES_URL)
            r.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            stem = [n for n in z.namelist() if n.endswith(".shp")][0][:-4]
            rdr = shapefile.Reader(shp=io.BytesIO(z.read(stem + ".shp")), dbf=io.BytesIO(z.read(stem + ".dbf")),
                                   shx=io.BytesIO(z.read(stem + ".shx")), encoding="utf-8")
            features = []
            for sr in rdr.shapeRecords():
                rec = sr.record.as_dict()
                iso = _iso2(rec)
                if not iso:
                    continue
                geom = sr.shape.__geo_interface__
                features.append({"type": "Feature", "properties": {
                    "iso": iso, "name": str(rec.get("NAME") or rec.get("ADMIN") or iso)},
                    "geometry": {"type": geom["type"], "coordinates": _round(geom["coordinates"])}})
        doc = {"type": "FeatureCollection", "features": features}
        with open(cached, "w", encoding="utf-8") as f:
            json.dump(doc, f, separators=(",", ":"))
    _DATA["doc"] = doc
    return _DATA


def countries_geojson() -> Dict[str, Any]:
    return _load()["doc"]


def geojson_file() -> str:
    """Path of the cached GeoJSON (downloads it the first time)."""
    _load()
    return os.path.join(cache_dir(), "ne_50m_admin_0_countries.geojson")


def names() -> Dict[str, str]:
    return {f["properties"]["iso"]: f["properties"]["name"] for f in countries_geojson()["features"]}


def locate(points: Sequence[Tuple[float, float]], share: float = 0.05) -> List[str]:
    """Countries that hold at least `share` of the given (lon, lat) points."""
    from shapely import STRtree
    from shapely.geometry import Point, shape

    data = _load()
    if "tree" not in data:
        feats = data["doc"]["features"]
        data["shapes"] = [shape(f["geometry"]) for f in feats]
        data["isos"] = [f["properties"]["iso"] for f in feats]
        data["tree"] = STRtree(data["shapes"])
    hits: Dict[str, int] = {}
    for lon, lat in points:
        p = Point(lon, lat)
        for i in data["tree"].query(p, predicate="intersects"):
            iso = data["isos"][int(i)]
            hits[iso] = hits.get(iso, 0) + 1
    need = max(1, int(share * len(points)))
    return sorted(iso for iso, n in hits.items() if n >= need)
