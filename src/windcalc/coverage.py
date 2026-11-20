"""What the tool can do in each country, by topic: wind code, wind map layers, site data, seismic.

Built from the code registry and the map layers on this machine, so it stays true as codes and
layers are added. Countries are ISO 3166-1 alpha-2 codes (GB for the United Kingdom).

Standard library only. Country outlines for drawing live in site/countries.py.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

# National members of CEN: EN 1991-1-4 is their national wind standard, each with its own annex.
CEN_MEMBERS = (
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IS", "IE", "IT", "LV",
    "LT", "LU", "MT", "NL", "MK", "NO", "PL", "PT", "RO", "RS", "SK", "SI", "ES", "SE", "CH", "TR", "GB",
)
# Code keys name the annex, not always the ISO code.
ANNEX_COUNTRY = {"UK": "GB"}
# Seismic is not started. These are the codes a seismic module would follow, by country.
SEISMIC_PLANNED = {
    **{c: "EN 1998-1 with the national annex" for c in CEN_MEMBERS},
    "IN": "IS 1893 (Part 1)",
    "US": "ASCE 7-22 Chapters 11 to 23, USGS design values",
}

TOPICS = [
    {"key": "wind", "title": "Wind code", "summary": "Which wind code and national annex the calculation follows.",
     "items": [
         {"status": "annex", "label": "Annex modelled", "help": "Code and national annex built and tested."},
         {"status": "annex_partial", "label": "Annex partly modelled",
          "help": "Built, with named gaps (see the code's notes)."},
         {"status": "recommended", "label": "Recommended values",
          "help": "EN 1991-1-4 with CEN recommended values. Check the national annex's own values."},
         {"status": "planned", "label": "Planned", "help": "A code or annex module is planned."},
     ]},
    {"key": "maps", "title": "Wind maps",
     "summary": "Where the basic wind velocity is read from a map layer at the site.",
     "items": [
         {"status": "layer", "label": "Map layer", "help": "A traced or open map layer covers it on this machine."},
         {"status": "no_layer", "label": "Typed by hand",
          "help": "A code is ready but no map layer covers it. Type the value, or trace the map (docs/MAP_LAYERS.md)."},
     ]},
    {"key": "site", "title": "Site data", "summary": "Ground height, land cover by direction and distance to the sea.",
     "items": [
         {"status": "global", "label": "Worldwide",
          "help": "Elevation 90 m (Copernicus), land cover 10 m (ESA WorldCover), coastline (Natural Earth). "
                  "Category IV needs building heights: not yet."},
     ]},
    {"key": "seismic", "title": "Seismic",
     "summary": "Not started. Seismic maps will use the same layer format as wind.",
     "items": [
         {"status": "layer", "label": "Map layer", "help": "A seismic map layer covers it on this machine."},
         {"status": "planned", "label": "Planned", "help": "The code a seismic module would follow."},
     ]},
]


def country_of(code_key: str) -> Optional[str]:
    """ISO code of the country a code key's annex belongs to; None for CEN recommended values."""
    annex = code_key.split("/", 1)[1] if "/" in code_key else ""
    if annex in ("", "CEN"):
        return None
    iso = ANNEX_COUNTRY.get(annex, annex)
    return iso if len(iso) == 2 and iso.isalpha() else None


def wind_codes() -> Dict[str, Dict[str, Any]]:
    """Wind code status per country, from the registry (available and planned codes)."""
    from .codes import PLANNED, available

    out: Dict[str, Dict[str, Any]] = {}
    codes = available()
    cen = next((c for c in codes if c.key.endswith("/CEN")), None)
    if cen is not None:
        for iso in CEN_MEMBERS:
            out[iso] = {"status": "recommended", "code": cen.key, "title": cen.title,
                        "note": "The national annex is not modelled. Check its values against the recommended ones.",
                        "planned": None, "planned_title": ""}
    for c in codes:
        iso = country_of(c.key)
        if iso:
            out[iso] = {"status": "annex" if c.status == "complete" else "annex_partial", "code": c.key,
                        "title": c.title, "note": c.notes, "planned": None, "planned_title": ""}
    for p in PLANNED:
        iso = country_of(p["key"])
        if not iso:
            continue
        row = out.get(iso)
        if row and row["status"] in ("annex", "annex_partial"):
            continue
        if row:
            row.update(planned=p["key"], planned_title=p["title"])
        else:
            out[iso] = {"status": "planned", "code": None, "title": p["title"], "note": p.get("notes", ""),
                        "planned": p["key"], "planned_title": p["title"]}
    return out


Locator = Callable[[Sequence[Tuple[float, float]]], List[str]]


def layer_countries(layer: Any, locate: Optional[Locator] = None) -> List[str]:
    """Countries a map layer covers: the layer's own "countries" list, else the countries of the code
    annexes it serves, else (if a locator is given) the countries its lines or zones fall in."""
    explicit = layer.meta.get("countries")
    if explicit:
        return sorted({str(c).upper() for c in explicit})
    from_codes = sorted({iso for k in layer.codes for iso in [country_of(k)] if iso})
    if from_codes:
        return from_codes
    return sorted(locate(layer.sample_points())) if locate else []


def build(layers: Sequence[Any], countries_of_layer: Dict[str, List[str]]) -> Dict[str, Any]:
    """Status per country and topic. Countries not listed have no wind code, no layers and nothing planned."""
    wind = wind_codes()
    maps: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for layer in layers:
        d = layer.describe()
        row = {k: d[k] for k in ("id", "title", "kind", "parameter", "unit", "min", "max", "codes", "folder", "source")}
        for iso in countries_of_layer.get(layer.id, []):
            maps.setdefault(iso, {}).setdefault(d["hazard"], []).append(row)
    countries: Dict[str, Dict[str, Any]] = {}
    for iso in sorted(set(wind) | set(maps) | set(SEISMIC_PLANNED)):
        w = wind.get(iso)
        wind_layers = maps.get(iso, {}).get("wind", [])
        seismic_layers = maps.get(iso, {}).get("seismic", [])
        has_code = bool(w and w["code"])
        countries[iso] = {
            "wind": w["status"] if w else "none",
            "wind_planned": bool(w and w["planned"]),
            "maps": "layer" if wind_layers else "no_layer" if has_code else "none",
            "seismic": "layer" if seismic_layers else "planned" if iso in SEISMIC_PLANNED else "none",
            "code": w,
            "wind_layers": wind_layers,
            "seismic_layers": seismic_layers,
            "seismic_code": SEISMIC_PLANNED.get(iso, ""),
        }
    counts = {t["key"]: {} for t in TOPICS}
    for row in countries.values():
        for key in ("wind", "maps", "seismic"):
            counts[key][row[key]] = counts[key].get(row[key], 0) + 1
        if row["wind_planned"] and row["wind"] != "planned":
            counts["wind"]["planned"] = counts["wind"].get("planned", 0) + 1
    return {"topics": TOPICS, "countries": countries, "counts": counts}
