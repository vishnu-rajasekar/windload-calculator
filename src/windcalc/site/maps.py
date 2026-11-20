"""Map layers: a code input read from a map at a site. The basic wind velocity today; seismic and
snow maps use the same format.

A layer is a GeoJSON FeatureCollection (longitude, latitude in WGS84) with a "windcalc" block that
says what it is and where it came from. Two kinds:

  zones     polygons, each with one value. A site takes the value of the zone it is in.
  contours  lines of equal value. A site is interpolated between the nearest line and the
            nearest line with a different value ("linear"), or takes the higher of the two ("upper").

Layers come from three folders:

  auto      made automatically from open data (see auto_maps.py), in .cache/maps/
  open      shared layers, in data/maps/ (in git)
  licensed  layers from a licensed standard, in data/licensed/maps/ (git ignores it)

Geometry is handled by shapely. Distances are measured in metres in a local azimuthal
equidistant projection around the site (pyproj).
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import shapely
from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import LineString, Point, box, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points, unary_union

from ..paths import licensed_dir, open_maps_dir
from ..values import Issue, Value, missing
from .sources import cache_dir

SCHEMA = "windcalc.hazardmap/0.1"
KINDS = ("zones", "contours")
HAZARDS = ("wind", "seismic", "snow")
RULES = {"zones": ("zone",), "contours": ("linear", "upper")}
FOLDERS = ("auto", "open", "licensed")
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
DEFAULT_GAP_KM = 50.0
DEFAULT_BOUNDARY_KM = 1.0
ORIGIN = Point(0.0, 0.0)


class LayerError(ValueError):
    def __init__(self, errors: List[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def folder_path(folder: str) -> str:
    if folder == "auto":
        return os.path.join(cache_dir(), "maps")
    if folder == "open":
        return open_maps_dir()
    if folder == "licensed":
        return os.path.join(licensed_dir(), "maps")
    raise LayerError(["folder must be one of %s" % ", ".join(FOLDERS)])


def folder_label(folder: str) -> str:
    return {"auto": ".cache/maps", "open": "data/maps", "licensed": "data/licensed/maps"}[folder]


def _local(lat: float, lon: float) -> Callable[[BaseGeometry], BaseGeometry]:
    """Projects geometry to metres around the site (azimuthal equidistant, WGS84 ellipsoid).

    Lines are first split into pieces of at most 0.01 degree, so an edge that runs along a parallel in
    the file stays on that parallel after projection."""
    t = Transformer.from_crs("EPSG:4326", "+proj=aeqd +lat_0=%.8f +lon_0=%.8f +ellps=WGS84 +units=m" % (lat, lon),
                             always_xy=True)
    def to_m(g: BaseGeometry) -> BaseGeometry:
        def xy_to_m(xy):
            return np.column_stack(t.transform(xy[:, 0], xy[:, 1]))

        return shapely.transform(shapely.segmentize(g, 0.01), xy_to_m)

    return to_m


def _window(lat: float, lon: float, km: float) -> BaseGeometry:
    dlat = km / 110.574
    dlon = km / max(1e-6, 111.320 * math.cos(math.radians(lat)))
    return box(lon - dlon, lat - dlat, lon + dlon, lat + dlat)


def _number(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)) and math.isfinite(v):
        return float(v)
    if isinstance(v, str):
        try:
            f = float(v.strip())
        except ValueError:
            return None
        return f if math.isfinite(f) else None
    return None


# ------------------------------------------------------------------ reading and checking


def _check_meta(meta: Any) -> List[str]:
    if not isinstance(meta, dict):
        return ['the file needs a "windcalc" block that says what the layer is (see docs/MAP_LAYERS.md)']
    errors = []
    if meta.get("schema") != SCHEMA:
        errors.append("schema must be %r" % SCHEMA)
    if not isinstance(meta.get("id"), str) or not ID_PATTERN.match(meta["id"]):
        errors.append("id must be 1 to 64 lower-case letters, digits, '.', '-' or '_'")
    for key in ("title", "parameter", "source"):
        if not isinstance(meta.get(key), str) or not meta[key].strip():
            errors.append("%s is required" % key)
    if meta.get("hazard") not in HAZARDS:
        errors.append("hazard must be one of %s" % ", ".join(HAZARDS))
    kind = meta.get("kind")
    if kind not in KINDS:
        errors.append("kind must be one of %s" % ", ".join(KINDS))
    elif meta.get("rule", RULES[kind][0]) not in RULES[kind]:
        errors.append("rule for %s must be one of %s" % (kind, ", ".join(RULES[kind])))
    codes = meta.get("codes")
    if not isinstance(codes, list) or not codes or not all(isinstance(c, str) and c for c in codes):
        errors.append("codes must list at least one code key, for example EN1991-1-4/UK")
    for key in ("max_gap_km", "boundary_km"):
        if key in meta and (_number(meta[key]) is None or (_number(meta[key]) or 0.0) < 0):
            errors.append("%s must be a number of km, 0 or more" % key)
    countries = meta.get("countries", [])
    if not isinstance(countries, list) or not all(
            isinstance(c, str) and len(c) == 2 and c.isalpha() for c in countries):
        errors.append('countries must list ISO 3166-1 alpha-2 codes, for example ["GB"]')
    for key in ("unit", "edition", "licence", "value_field", "label_field"):
        if key in meta and not isinstance(meta[key], str):
            errors.append("%s must be text" % key)
    return errors


def _geometry(geom: Dict[str, Any], where: str, areas: bool, errors: List[str]) -> Optional[BaseGeometry]:
    try:
        g = shape(geom)
    except Exception as err:  # shapely raises several types for bad coordinates
        errors.append("%s: the geometry cannot be read (%s)" % (where, err))
        return None
    if g.is_empty:
        errors.append("%s: empty geometry" % where)
        return None
    x0, y0, x1, y1 = g.bounds
    if not (-180.0 <= x0 and x1 <= 180.0 and -90.0 <= y0 and y1 <= 90.0):
        errors.append("%s: coordinates like [%g, %g] are not longitude, latitude. Export the layer in EPSG:4326."
                      % (where, x0, y0))
        return None
    if areas and not g.is_valid:
        fixed = shapely.make_valid(g)
        polys = [p for p in getattr(fixed, "geoms", [fixed]) if p.geom_type in ("Polygon", "MultiPolygon")]
        g = unary_union(polys) if polys else fixed
    return g


@dataclass
class Part:
    """One feature: a value with its area (zones, coverage) or lines (contours)."""

    value: Optional[float]
    label: str
    role: str  # "value" | "coverage"
    check: str  # a note shown as a check when the site falls in this feature
    geom: BaseGeometry


def _parse_feature(feat: Any, i: int, kind: str, vfield: str, lfield: str, errors: List[str]) -> Optional[Part]:
    where = "feature %d" % (i + 1)
    if not isinstance(feat, dict) or feat.get("type") != "Feature" or not isinstance(feat.get("geometry"), dict):
        errors.append("%s: not a GeoJSON Feature with a geometry" % where)
        return None
    props = feat.get("properties") or {}
    role = "coverage" if props.get("role") == "coverage" else "value"
    gtype = feat["geometry"].get("type")
    areas = role == "coverage" or kind == "zones"
    allowed = ("Polygon", "MultiPolygon") if areas else ("LineString", "MultiLineString")
    if gtype not in allowed:
        what = "the coverage area" if role == "coverage" else "a %s layer" % kind
        errors.append("%s: %s needs %s geometry, found %s" % (where, what, " or ".join(allowed), gtype))
        return None
    value = None
    if role == "value":
        value = _number(props.get(vfield))
        if value is None:
            errors.append("%s: property %r must be a number" % (where, vfield))
            return None
    g = _geometry(feat["geometry"], where, areas, errors)
    if g is None:
        return None
    return Part(value, str(props.get(lfield) or ""), role, str(props.get("check") or ""), g)


@dataclass
class Layer:
    meta: Dict[str, Any]
    parts: List[Part]
    coverage: Optional[BaseGeometry]
    doc: Dict[str, Any]
    folder: str = ""
    file: str = ""

    def __post_init__(self) -> None:
        self.tree = STRtree([p.geom for p in self.parts])

    @property
    def id(self) -> str:
        return self.meta["id"]

    @property
    def kind(self) -> str:
        return self.meta["kind"]

    @property
    def parameter(self) -> str:
        return self.meta["parameter"]

    @property
    def codes(self) -> List[str]:
        return list(self.meta["codes"])

    @property
    def unit(self) -> str:
        return self.meta.get("unit", "")

    @property
    def rule(self) -> str:
        return self.meta.get("rule", RULES[self.kind][0])

    def sample_points(self, limit: int = 400) -> List[Tuple[float, float]]:
        """Up to `limit` (lon, lat) points spread over the layer's features."""
        pts = shapely.get_coordinates([p.geom for p in self.parts])
        step = max(1, len(pts) // limit)
        return [(float(x), float(y)) for x, y in pts[::step]]

    def describe(self) -> Dict[str, Any]:
        values = sorted({p.value for p in self.parts if p.value is not None})
        geoms = [p.geom for p in self.parts] + ([self.coverage] if self.coverage is not None else [])
        x0, y0, x1, y1 = shapely.total_bounds(geoms)
        return {
            "id": self.id, "title": self.meta["title"], "hazard": self.meta["hazard"], "kind": self.kind,
            "codes": self.codes, "parameter": self.parameter, "unit": self.unit, "rule": self.rule,
            "source": self.meta["source"], "edition": self.meta.get("edition", ""),
            "licence": self.meta.get("licence", ""), "value_field": self.meta.get("value_field") or "value",
            "label_field": self.meta.get("label_field") or "label",
            "countries": [c.upper() for c in self.meta.get("countries") or []],
            "folder": self.folder, "file": self.file, "features": len(self.parts),
            "coverage": self.coverage is not None,
            "values": values[:60], "min": values[0], "max": values[-1],
            "bbox": [float(x0), float(y0), float(x1), float(y1)],
        }

    # -------------------------------------------------------------- lookup

    def lookup(self, lat: float, lon: float) -> Tuple[Value, List[Issue], Dict[str, Any]]:
        """The layer's value at a site, with checks. Missing (with a reason) if the map does not cover it."""
        title = self.meta["title"]
        if self.kind == "zones":
            value, how, issues = self._zones(lat, lon)
        else:
            value, how, issues = self._contours(lat, lon)
        detail = {"layer": self.id, "title": title, "parameter": self.parameter, "how": how}
        if value is None:
            return missing(self.unit, "%s: %s" % (title, how)), issues, detail
        note = "%s: %s. Source: %s" % (title, how, self.meta["source"])
        return Value(round(value, 3), self.unit, "inferred", note), issues, detail

    def _zones(self, lat: float, lon: float) -> Tuple[Optional[float], str, List[Issue]]:
        title, unit = self.meta["title"], self.unit
        site = Point(lon, lat)
        inside = [self.parts[int(i)] for i in self.tree.query(site, predicate="intersects")]
        if not inside:
            return None, "the site is outside every zone on this map", []
        issues: List[Issue] = []
        best = max(inside, key=lambda p: p.value or 0.0)
        v = float(best.value or 0.0)
        if len({p.value for p in inside}) > 1:
            found = ", ".join("%g" % (p.value or 0) for p in inside)
            issues.append(Issue("check", "The site is on a boundary or in overlapping zones on '%s' (%s %s). The "
                                "higher value is used." % (title, found, unit)))
        if best.check:
            issues.append(Issue("check", best.check))
        km = _number(self.meta.get("boundary_km", DEFAULT_BOUNDARY_KM)) or 0.0
        if km > 0:
            win = _window(lat, lon, km * 1.5)
            higher = [self.parts[int(i)] for i in self.tree.query(win)]
            higher = [p for p in higher if (p.value or 0.0) > v]
            if higher:
                to_m = _local(lat, lon)
                near = [(to_m(p.geom.intersection(win)).distance(ORIGIN) / 1000.0, p) for p in higher]
                near = [(d, p) for d, p in near if d <= km]
                if near:
                    d, p = min(near, key=lambda t: t[0])
                    issues.append(Issue("check", "The site is %.1f km from a zone with %s = %g %s on '%s'. Check the "
                                        "boundary on the original map." % (d, self.parameter, p.value, unit, title)))
        if not best.label:
            how = "zone with %g %s" % (v, unit)
        else:
            how = best.label if "zone" in best.label.lower() else "zone %s" % best.label
        return v, how, issues

    def _contours(self, lat: float, lon: float) -> Tuple[Optional[float], str, List[Issue]]:
        title, unit = self.meta["title"], self.unit
        if self.coverage is not None and not self.coverage.intersects(Point(lon, lat)):
            return None, "the site is outside the area this map covers", []
        to_m = _local(lat, lon)
        lines = sorted(((g.distance(ORIGIN) / 1000.0, p, g) for p in self.parts for g in [to_m(p.geom)]),
                       key=lambda t: t[0])
        d1, c1, g1 = lines[0]
        v1 = float(c1.value or 0.0)
        gap = _number(self.meta.get("max_gap_km", DEFAULT_GAP_KM)) or DEFAULT_GAP_KM
        if self.coverage is None and d1 > gap:
            how = "the nearest contour line is %.0f km away (more than %g km), so the site is taken as off the map"
            return None, how % (d1, gap), []
        if d1 < 1e-3:
            return v1, "on the %g contour" % v1, []
        others = [t for t in lines if (t[1].value or 0.0) != v1]
        if not others:
            return v1, "only one contour value (%g) on the map" % v1, [
                Issue("check", "'%s' has a single contour value, so nothing can be interpolated." % title)]
        d2, c2, g2 = others[0]
        v2 = float(c2.value or 0.0)
        q1, q2 = nearest_points(ORIGIN, g1)[1], nearest_points(ORIGIN, g2)[1]
        reach = LineString([(0.0, 0.0), q2.coords[0]])
        # Touching a line's end counts too, so use intersects rather than crosses.
        if any(reach.intersects(g) for _, p, g in lines if p.value == c1.value):
            return v1, "beyond the %g contour, with no further line on that side" % v1, [
                Issue("check", "The site is beyond the %g %s contour on '%s', with no further line on that side. "
                      "The contour value is used; check the original map." % (v1, unit, title))]
        if _at_open_end(g1, q1) or _at_open_end(g2, q2):
            top = max(v1, v2)
            return top, "past the end of the %g and %g contour lines" % (v1, v2), [
                Issue("check", "The site is past the end of the contour lines on '%s', so it is not clear that it "
                      "lies between the %g and %g lines. The higher value is used; check the original map."
                      % (title, v1, v2))]
        if self.rule == "upper":
            return max(v1, v2), "higher of the %g and %g contours (%.1f and %.1f km away)" % (v1, v2, d1, d2), []
        v = v1 + (v2 - v1) * d1 / (d1 + d2)
        return v, "interpolated between the %g and %g contours (%.1f and %.1f km away)" % (v1, v2, d1, d2), []


def _at_open_end(g: BaseGeometry, q: Point, tol_m: float = 1.0) -> bool:
    """True if q is at an open end of one of the lines in g (projected metres)."""
    for part in getattr(g, "geoms", [g]):
        cs = list(part.coords)
        if cs and cs[0] != cs[-1] and (Point(cs[0]).distance(q) < tol_m or Point(cs[-1]).distance(q) < tol_m):
            return True
    return False


def parse(doc: Any, folder: str = "", file: str = "") -> Layer:
    """Check a layer document and read it. Raises LayerError with every problem found."""
    if not isinstance(doc, dict) or doc.get("type") != "FeatureCollection" or not isinstance(doc.get("features"), list):
        raise LayerError(["a map layer must be a GeoJSON FeatureCollection"])
    meta = doc.get("windcalc")
    errors = _check_meta(meta)
    crs = ((doc.get("crs") or {}).get("properties") or {}).get("name", "")
    if crs and not any(s in str(crs).upper() for s in ("CRS84", "4326")):
        errors.append("coordinates are in %s; export the layer in EPSG:4326 (longitude, latitude)" % crs)
    if errors:
        raise LayerError(errors)
    kind = meta["kind"]
    vfield, lfield = meta.get("value_field") or "value", meta.get("label_field") or "label"
    parts: List[Part] = []
    cover: List[BaseGeometry] = []
    for i, feat in enumerate(doc["features"]):
        part = _parse_feature(feat, i, kind, vfield, lfield, errors)
        if part is not None:
            if part.role == "coverage":
                cover.append(part.geom)
            else:
                parts.append(part)
        if len(errors) >= 20:
            errors.append("stopped after 20 problems")
            break
    if not parts and not errors:
        errors.append("the layer has no %s with a %r value" % ("zones" if kind == "zones" else "contour lines", vfield))
    if errors:
        raise LayerError(errors)
    return Layer(dict(meta), parts, unary_union(cover) if cover else None, doc, folder, file)


# ------------------------------------------------------------------ files

_CACHE: Dict[str, Tuple[float, Layer]] = {}
_LOCK = threading.Lock()


def _read(path: str, folder: str) -> Layer:
    mtime = os.path.getmtime(path)
    hit = _CACHE.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as err:
        raise LayerError(["cannot read the file: %s" % err]) from None
    layer = parse(doc, folder, "%s/%s" % (folder_label(folder), os.path.basename(path)))
    with _LOCK:
        _CACHE[path] = (mtime, layer)
    return layer


def load_layers() -> Tuple[List[Layer], List[Dict[str, Any]]]:
    """Every layer in the auto, open and licensed folders, and the files that could not be read."""
    layers: List[Layer] = []
    problems: List[Dict[str, Any]] = []
    seen: Dict[str, str] = {}
    for folder in FOLDERS:
        d = folder_path(folder)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if not name.endswith((".geojson", ".json")):
                continue
            label = "%s/%s" % (folder_label(folder), name)
            try:
                layer = _read(os.path.join(d, name), folder)
            except LayerError as err:
                problems.append({"file": label, "errors": err.errors})
                continue
            if layer.id in seen:
                problems.append({"file": label, "errors": ["id %r is already used by %s" % (layer.id, seen[layer.id])]})
                continue
            seen[layer.id] = label
            layers.append(layer)
    return layers, problems


def find_layer(layer_id: str) -> Optional[Layer]:
    return next((x for x in load_layers()[0] if x.id == layer_id), None)


def write_layer(doc: Dict[str, Any], folder: str) -> Layer:
    """Check a layer and write it to a folder, replacing a file with the same id there."""
    layer = parse(doc, folder)
    d = folder_path(folder)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "%s.geojson" % layer.id)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"))
    os.replace(tmp, path)
    return _read(path, folder)


def save_layer(doc: Dict[str, Any], folder: str = "licensed", replace: bool = False) -> Layer:
    """Check an imported layer and write it to data/licensed/maps (default) or data/maps."""
    if folder not in ("open", "licensed"):
        raise LayerError(["imported layers go to the open or licensed folder"])
    layer = parse(doc, folder)
    existing = find_layer(layer.id)
    if existing and (not replace or existing.folder != folder):
        raise LayerError(["a layer with id %r already exists (%s)%s" % (
            layer.id, existing.file, "" if existing.folder == folder else "; remove it there first")])
    return write_layer(doc, folder)


def delete_layer(layer_id: str) -> bool:
    layer = find_layer(layer_id)
    if layer is None:
        return False
    if layer.folder == "auto":
        raise LayerError(["%r is made automatically from open data; it cannot be deleted" % layer_id])
    path = os.path.join(folder_path(layer.folder), os.path.basename(layer.file))
    os.remove(path)
    with _LOCK:
        _CACHE.pop(path, None)
    return True


# ------------------------------------------------------------------ site lookup


def lookup_site(code_key: str, lat: float, lon: float, layers: Optional[List[Layer]] = None) -> Dict[str, Any]:
    """Values for one code form at a site, from every layer that serves that code.

    If two layers fill the same input and disagree, the higher value is used and a check is raised.
    """
    if layers is None:
        layers = load_layers()[0]
    hits: List[Dict[str, Any]] = []
    rows: Dict[str, List[Tuple[Layer, Value, List[Issue]]]] = {}
    for layer in layers:
        if code_key not in layer.codes:
            continue
        val, iss, detail = layer.lookup(lat, lon)
        hits.append({**detail, "value": val.to_dict(), "issues": [i.to_dict() for i in iss]})
        rows.setdefault(layer.parameter, []).append((layer, val, iss))
    values: Dict[str, Value] = {}
    issues: List[Issue] = []
    for param, found in rows.items():
        good = sorted((r for r in found if not r[1].missing), key=lambda r: r[1].value, reverse=True)
        if not good:
            values[param] = found[0][1]
            issues.append(Issue("info", "No map layer for %s covers this site (%s). Type the value from your copy "
                                "of the standard." % (param, "; ".join(r[1].note for r in found))))
            continue
        layer, val, iss = good[0]
        values[param] = val
        issues.extend(iss)
        if len({r[1].value for r in good}) > 1:
            issues.append(Issue("check", "Map layers disagree on %s at this site (%s). The highest is used." % (
                param, ", ".join("%s: %g" % (r[0].meta["title"], r[1].value) for r in good))))
    return {"code": code_key, "values": {k: v.to_dict() for k, v in values.items()},
            "issues": [i.to_dict() for i in issues], "layers": hits}
