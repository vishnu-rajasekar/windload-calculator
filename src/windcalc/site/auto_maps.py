"""Map layers made automatically from open data, so nobody has to trace a map.

  fr-vb0  France. NF EN 1991-1-4/NA wind zones as an open GeoJSON by AREP (L'hypercube),
          Licence Ouverte 2.0. Canton outlines (IGN GEOFLA 1997), joined into one area per vb,0.
  de-vb0  Germany. The DIBt list "Windzonen nach Verwaltungsgrenzen" (2 June 2022), the
          official assignment of DIN EN 1991-1-4/NA wind zones to administrative areas, read per
          Kreis on BKG VG2500 Kreis outlines (dl-de/by-2-0). Where the list splits a Kreis between
          zones, or a Kreis cannot be found in it, the highest zone is used with a check.

Each is downloaded once, turned into an ordinary map layer in .cache/maps/ and read like any other
layer. Set WINDCALC_AUTO_MAPS=0 to turn this off (the tests do).
"""

from __future__ import annotations

import difflib
import io
import os
import re
import threading
import time
import zipfile
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Sequence, Tuple

import httpx
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

from . import maps
from .sources import USER_AGENT, cache_dir

FR_URL = "https://gitlab.com/arep-dev/EC1_GeoJSON/-/raw/main/ec1_windCoeff.geojson"
FR_PAGE = "https://lhypercube.arep.fr/en/blog/ec1_wind/"
DE_URL = ("https://www.dibt.de/fileadmin/dibt-website/Dokumente/Referat/P5/Technische_Bestimmungen/"
          "Windzonen_nach_Verwaltungsgrenzen.xlsx")
DE_PAGE = "https://www.dibt.de/de/wir-bieten/technische-baubestimmungen"
DE_AREAS_URL = "https://daten.gdz.bkg.bund.de/produkte/vg/vg2500/aktuell/vg2500_12-31.utm32s.shape.zip"
# DIN EN 1991-1-4/NA, Table NA.A.1: fundamental value of the basic wind velocity per wind zone.
DE_ZONE_VB0 = {1: 22.5, 2: 25.0, 3: 27.5, 4: 30.0}
LAND_NAMES = {
    "SH": "Schleswig-Holstein", "HH": "Hamburg", "NI": "Niedersachsen", "HB": "Bremen", "NW": "Nordrhein-Westfalen",
    "HE": "Hessen", "RP": "Rheinland-Pfalz", "BW": "Baden-Württemberg", "BY": "Bayern", "SL": "Saarland",
    "BE": "Berlin", "BB": "Brandenburg", "MV": "Mecklenburg-Vorpommern", "SN": "Sachsen", "ST": "Sachsen-Anhalt",
    "TH": "Thüringen",
}

_LOCK = threading.Lock()
_DONE: Dict[str, str] = {}  # provider id -> "" when ready, or the reason it failed
_FAILED_AT: Dict[str, float] = {}
RETRY_S = 300.0


def _meta(**kw: Any) -> Dict[str, Any]:
    return {"schema": maps.SCHEMA, "hazard": "wind", "kind": "zones", "unit": "m/s", "parameter": "vb0",
            "codes": ["EN1991-1-4/CEN"], **kw}


# ------------------------------------------------------------------ France


def france_layer(doc: Dict[str, Any]) -> Dict[str, Any]:
    """AREP's canton GeoJSON (property V_B0) joined into one zone per vb,0 value."""
    groups: Dict[float, List[Any]] = {}
    for f in doc.get("features", []):
        v = maps._number((f.get("properties") or {}).get("V_B0"))
        if v is None or not f.get("geometry"):
            continue
        g = shape(f["geometry"])
        groups.setdefault(v, []).append(g if g.is_valid else g.buffer(0))
    if not groups:
        raise maps.LayerError(["the French file has no V_B0 values"])
    feats = [{"type": "Feature", "properties": {"value": v, "label": "vb,0 = %g m/s" % v},
              "geometry": mapping(unary_union(gs).buffer(0))} for v, gs in sorted(groups.items())]
    return {"type": "FeatureCollection", "features": feats, "windcalc": _meta(
        id="fr-vb0", title="France: NF EN 1991-1-4/NA wind zones", countries=["FR"], boundary_km=2.0,
        source="AREP L'hypercube EC1 GeoJSON (%s), after NF EN 1991-1-4/NA (2008); canton outlines IGN GEOFLA "
               "1997. Licence Ouverte 2.0" % FR_PAGE,
        licence="Licence Ouverte 2.0 (Etalab)", edition="NF EN 1991-1-4/NA 2008")}


# ------------------------------------------------------------------ Germany

LAND_AGS = {"SH": "01", "HH": "02", "NI": "03", "HB": "04", "NW": "05", "HE": "06", "RP": "07", "BW": "08",
            "BY": "09", "SL": "10", "BE": "11", "BB": "12", "MV": "13", "SN": "14", "ST": "15", "TH": "16"}
_PREFIX = re.compile(r"^(landkreise|landkreis|kreise|kreis|kreisfreien städte|kreisfreie städte|kreisfreie stadt|"
                     r"stadtkreis|stadt|lk|landeshauptstadt|regierungsbezirk)\s+")


@dataclass
class Area:
    """A Kreis or Regierungsbezirk from BKG VG250/VG2500: official key (AGS), name, outline (WGS84)."""

    ags: str
    name: str
    geom: Any = None

    @property
    def keys(self) -> set:
        n = _norm(self.name)
        keys = {n, _norm(self.name, parens=False)}
        if n.endswith("kreis") and len(n) > 9:
            keys.add(n[:-5])
        return keys


def _norm(text: str, parens: bool = True) -> str:
    t = text.lower().strip()
    if not parens:
        t = re.sub(r"\([^)]*\)", "", t)
    while True:
        u = _PREFIX.sub("", t.strip())
        if u == t.strip():
            break
        t = u
    return re.sub(r"[^a-zäöüß0-9]", "", t)


def _match(token: str, areas: Sequence[Area]) -> List[Area]:
    """Areas a name from the DIBt list refers to: exact, then contained, then a close spelling."""
    t1, t2 = _norm(token), _norm(token, parens=False)
    if len(t2) < 3:
        return []
    found = [a for a in areas if {t1, t2} & a.keys]
    if not found and len(t2) >= 6:
        found = [a for a in areas if any(t2 in k for k in a.keys)]
    if not found:
        close = difflib.get_close_matches(t2, [k for a in areas for k in a.keys], n=1, cutoff=0.85)
        found = [a for a in areas if close and close[0] in a.keys]
    return found


def _entries(rows: Sequence[Sequence[Any]]) -> List[Dict[str, Any]]:
    """Numbered entries of a Land sheet, each with its continuation rows. Text before the first entry that
    names a zone becomes a Land-wide entry (Hamburg's sheet is a sentence)."""
    out: List[Dict[str, Any]] = []
    for row in rows:
        cells = ["" if c is None else str(c).strip() for c in row] + ["", "", "", ""]
        num = cells[0].rstrip(". ")
        # Column 3 is the zone; column 4 is a remark, where "soweit nicht in Windzone 4" names an exception.
        zones = [int(z) for z in re.findall(r"Windzone\s*(\d)", cells[2])]
        remark = [int(z) for z in re.findall(r"Windzone\s*(\d)", " ".join(cells[3:]))]
        if re.match(r"^\d+(\.\d+)*$", num):
            out.append({"num": num, "text": cells[1], "zones": zones, "remark": remark,
                        "rows": [" | ".join(c for c in cells if c)]})
        elif out:
            out[-1]["zones"] += zones
            out[-1]["remark"] += remark
            out[-1]["rows"].append(" | ".join(c for c in cells if c))
        elif "windzone" in cells[1].lower():
            z = [int(x) for x in re.findall(r"Windzone\s*(\d)", cells[1])]
            out.append({"num": "0", "text": "", "zones": z, "remark": [], "rows": [cells[1]], "rest": True})
    return out


def dibt_kreis_zones(sheets: Dict[str, Sequence[Sequence[Any]]], kreise: Sequence[Area],
                     rbz: Sequence[Area]) -> Dict[str, Dict[str, Any]]:
    """Wind zones per Kreis (by AGS) from the DIBt list. Kreise the list does not name get the highest zone
    of their Land, so mistakes in reading the list can only raise a value, never lower it."""
    zones: Dict[str, set] = {}
    sheet_of: Dict[str, str] = {}
    sheet_zones: Dict[str, set] = {}  # every zone named on a Land's sheet, matched or not
    unread: Dict[str, List[Tuple[str, int]]] = {}  # names that match no Kreis, with their highest zone
    for title, rows in sheets.items():
        m = re.match(r"\s*([A-Z]{2})\s*\(?\s*\d+", title)
        if not m or m.group(1) not in LAND_AGS:
            continue
        code, prefix = m.group(1), LAND_AGS[m.group(1)]
        land = [k for k in kreise if k.ags.startswith(prefix)]
        for k in land:
            sheet_of[k.ags] = title.strip()
        header = next((i for i, r in enumerate(rows) if any("gemeindeschl" in str(c or "").lower() for c in r)), None)
        if header is not None:  # Nordrhein-Westfalen: one row per Kreis or Gemeinde, with its official key
            for r in rows[header + 1:]:
                key = r[1] if len(r) > 1 else None
                z = r[3] if len(r) > 3 else None
                ags = str(int(key)).zfill(8) if isinstance(key, (int, float)) else (re.findall(r"\d{8}", str(key or ""))
                                                                                   or [""])[0]
                if isinstance(z, (int, float)) and int(z) in DE_ZONE_VB0:
                    sheet_zones.setdefault(prefix, set()).add(int(z))
                    if ags:
                        zones.setdefault(ags[:5], set()).add(int(z))
            continue
        entries = _entries(rows)
        last: List[int] = []
        rest: List[Dict[str, Any]] = []
        for i, e in enumerate(entries):
            z = [x for x in e["zones"] if x in DE_ZONE_VB0]
            if not z:
                nxt = entries[i + 1]["num"] if i + 1 < len(entries) else ""
                if nxt.startswith(e["num"] + ".") and not e["remark"]:
                    continue  # a heading such as "9.6 Schwaben" over its own sub-entries
                z = list(last)  # Mecklenburg-Vorpommern lists several entries under one zone
            else:
                last = z
            z = sorted(set(z) | {x for x in e["remark"] if x in DE_ZONE_VB0})
            sheet_zones.setdefault(prefix, set()).update(z)
            if e.get("rest") or "übrige" in e["text"].lower():
                rest.append({**e, "zones": z})
                continue
            targets: List[Area] = []
            if "regierungsbezirk" in e["text"].lower():
                for token in re.split(r",|;|:", e["text"]):
                    targets += [k for r in _match(token, [x for x in rbz if x.ags.startswith(prefix)])
                                for k in land if k.ags.startswith(r.ags)]
            else:
                for token in re.split(r",|;|:|\s+und\s+", e["text"]):
                    if not token.strip():
                        continue
                    t1, t2 = _norm(token), _norm(token, parens=False)
                    hit = [k for k in land if {t1, t2} & k.keys]  # an exact Kreis name first ("Stadt Bremen")
                    if not hit and t2 == _norm(LAND_NAMES[code]):
                        hit = land  # the whole Land ("Brandenburg", "Sachsen")
                    if not hit:
                        hit = _match(token, land)
                    if not hit:
                        hit = [k for r in _match(token, [x for x in rbz if x.ags.startswith(prefix)])
                               for k in land if k.ags.startswith(r.ags)]
                    if not hit and z:
                        unread.setdefault(prefix, []).append((token.strip(), max(z)))
                    targets += hit
            for k in targets:
                zones.setdefault(k.ags, set()).update(z)
        for e in rest:
            for k in land:
                if k.ags not in zones:
                    zones[k.ags] = set(e["zones"])
    out: Dict[str, Dict[str, Any]] = {}
    for k in kreise:
        prefix = k.ags[:2]
        land_zones = sheet_zones.get(prefix, set())
        if k.ags in zones and zones[k.ags]:
            row = {"zones": sorted(zones[k.ags]), "named": True, "sheet": sheet_of.get(k.ags, "")}
        elif land_zones:
            row = {"zones": sorted(land_zones), "named": False, "sheet": sheet_of.get(k.ags, "")}
        else:
            continue
        # A name the reader could not place, with a higher zone than this Kreis got, might lie in it.
        row["unplaced"] = [(t, z) for t, z in unread.get(prefix, []) if z > max(row["zones"])]
        out[k.ags] = row
    return out


def germany_layer(sheets: Dict[str, Sequence[Sequence[Any]]], kreise: Sequence[Area],
                  rbz: Sequence[Area]) -> Dict[str, Any]:
    """One zone per Kreis at the highest DIBt wind zone named for it."""
    rows = dibt_kreis_zones(sheets, kreise, rbz)
    feats = []
    for k in kreise:
        row = rows.get(k.ags)
        if row is None:
            continue
        top = max(row["zones"])
        v = DE_ZONE_VB0[top]
        props: Dict[str, Any] = {"value": v, "label": "Windzone %d" % top, "name": k.name, "ags": k.ags}
        notes = []
        if not row["named"]:
            notes.append("%s is not named in the DIBt list as read here. The highest zone named for its Land is used "
                         "(zone %d, vb,0 = %g m/s). Check sheet '%s' of the list (%s)."
                         % (k.name, top, v, row["sheet"], DE_PAGE))
        elif len(row["zones"]) > 1:
            listed = " and ".join(str(z) for z in row["zones"])
            notes.append("The DIBt list puts parts of %s in wind zones %s. The highest is used (zone %d, vb,0 = %g "
                         "m/s). Look the municipality up in sheet '%s' of the list (%s) and type vb,0 if it is lower."
                         % (k.name, listed, top, v, row["sheet"], DE_PAGE))
        if row.get("unplaced"):
            names = ", ".join("'%s' (zone %d)" % t for t in row["unplaced"])
            notes.append("The list for this Land also names %s, which could not be matched to a Kreis and has a "
                         "higher zone. Check whether the site lies there (sheet '%s')." % (names, row["sheet"]))
        if notes:
            props["check"] = " ".join(notes)
        feats.append({"type": "Feature", "properties": props, "geometry": mapping(k.geom)})
    if not feats:
        raise maps.LayerError(["no German wind zones could be read from the DIBt list"])
    return {"type": "FeatureCollection", "features": feats, "windcalc": _meta(
        id="de-vb0", title="Germany: DIBt wind zones by Kreis", countries=["DE"], boundary_km=2.0,
        source="DIBt, Zuordnung der Windzonen nach Verwaltungsgrenzen, Stand 2 June 2022 (%s); vb,0 per zone from "
               "DIN EN 1991-1-4/NA Table NA.A.1; Kreis outlines (c) GeoBasis-DE / BKG VG2500, dl-de/by-2-0" % DE_PAGE,
        licence="DIBt published list; BKG VG2500 dl-de/by-2-0", edition="DIN EN 1991-1-4/NA:2010-12")}


def _xlsx_sheets(data: bytes) -> Dict[str, List[Tuple[Any, ...]]]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    return {ws.title: list(ws.iter_rows(values_only=True)) for ws in wb.worksheets}


def _german_areas(client: httpx.Client) -> Tuple[List[Area], List[Area]]:
    """Kreise and Regierungsbezirke from BKG VG2500 (UTM 32N), outlines turned into longitude, latitude."""
    import shapefile
    from pyproj import Transformer
    from shapely.ops import transform

    path = os.path.join(cache_dir(), "vg2500.utm32s.shape.zip")
    if not os.path.exists(path):
        r = client.get(DE_AREAS_URL)
        r.raise_for_status()
        with open(path, "wb") as f:
            f.write(r.content)
    to_wgs = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True).transform
    out: Dict[str, List[Area]] = {}
    with zipfile.ZipFile(path) as z:
        for layer in ("KRS", "RBZ"):
            stem = [n for n in z.namelist() if n.upper().endswith("VG2500_%s.SHP" % layer)][0][:-4]
            rdr = shapefile.Reader(shp=io.BytesIO(z.read(stem + ".shp")), dbf=io.BytesIO(z.read(stem + ".dbf")),
                                   shx=io.BytesIO(z.read(stem + ".shx")), encoding="utf-8")
            out[layer] = [Area(str(rec["AGS"]), str(rec["GEN"]), transform(to_wgs, shape(shp.__geo_interface__)))
                          for shp, rec in ((sr.shape, sr.record.as_dict()) for sr in rdr.iterShapeRecords())]
    return out["KRS"], out["RBZ"]


# ------------------------------------------------------------------ making the layers


def _build(pid: str, client: httpx.Client) -> Dict[str, Any]:
    if pid == "fr-vb0":
        r = client.get(FR_URL)
        r.raise_for_status()
        return france_layer(r.json())
    r = client.get(DE_URL)
    r.raise_for_status()
    kreise, rbz = _german_areas(client)
    return germany_layer(_xlsx_sheets(r.content), kreise, rbz)


PROVIDERS = ("fr-vb0", "de-vb0")


def ensure(providers: Iterable[str] = PROVIDERS, force: bool = False) -> Dict[str, str]:
    """Make each automatic layer once (downloads on first use). Returns provider id -> failure reason ("" if ready)."""
    if os.environ.get("WINDCALC_AUTO_MAPS", "1") == "0":
        return {}
    with _LOCK:
        now = time.time()
        todo = [p for p in providers if force or p not in _DONE or (_DONE[p] and now - _FAILED_AT.get(p, 0) > RETRY_S)]
        for pid in todo:
            path = os.path.join(maps.folder_path("auto"), "%s.geojson" % pid)
            if os.path.exists(path) and not force:
                _DONE[pid] = ""
                continue
            try:
                with httpx.Client(timeout=60, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
                    maps.write_layer(_build(pid, client), "auto")
                _DONE[pid] = ""
            except (httpx.HTTPError, OSError, ValueError, KeyError, zipfile.BadZipFile) as err:
                _DONE[pid] = "%s could not be made: %s" % (pid, err)
                _FAILED_AT[pid] = now
        return dict(_DONE)
