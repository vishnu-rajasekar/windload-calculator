# Map layers

A map layer gives a code input for a site from a map, the way the Dlubal tool does. Where an official or openly licensed source exists, the layer is made automatically (see below); nobody has to trace anything. Today that is the basic wind velocity (`vb0` for EN 1991-1-4 recommended values, `vb_map` for the UK annex). The same format will carry seismic inputs (an IS 1893 zone factor, an EN 1998-1 national annex agR) and snow loads later; only the code module that uses them is new.

## What the app does with a layer

1. When you pick a site, every layer that serves the chosen code form is read at that point.
2. The value goes into the input with source **inferred** and a note naming the layer, how it was read ("interpolated between the 21.5 and 22 contours, 3.5 and 9.1 km away") and where the map came from.
3. A value you type always wins over the map.
4. Outside the map, the input stays **missing**. The app never takes the nearest value from a map that does not cover the site.

The layers are drawn on the site map (Site step, Map layers). The zoom button fits the map to a layer.

## Automatic layers

Made on first use from open data, cached in `.cache/maps/`, and refreshed by deleting that folder. Code: `src/windcalc/site/auto_maps.py`. Set `WINDCALC_AUTO_MAPS=0` to turn them off.

| Layer | Country | Source | Licence | How it is read |
| --- | --- | --- | --- | --- |
| `fr-vb0` | France (metropolitan) | AREP L'hypercube EC1 GeoJSON, after NF EN 1991-1-4/NA (2008), canton outlines IGN GEOFLA 1997 | Licence Ouverte 2.0 | Cantons joined into one zone per vb,0 (22, 24, 26, 28 m/s). |
| `de-vb0` | Germany | DIBt "Zuordnung der Windzonen nach Verwaltungsgrenzen" (2 June 2022), the official list; Kreis outlines BKG VG2500 | DIBt published list; BKG dl-de/by-2-0 | Each Kreis takes the highest wind zone the list names for it (zone 1 to 4 = 22.5, 25, 27.5, 30 m/s, DIN EN 1991-1-4/NA Table NA.A.1). 56 of 400 Kreise are split between zones in the list; they get the higher zone and a check that names the sheet to look the municipality up in. |

Both serve the `EN1991-1-4/CEN` form, which uses the CEN recommended values for everything else. The French and German annexes change other values too (terrain categories, the qp profile), and those are not modelled yet, so the code's notes say so.

**Looked at and not used:**

- DTU's 50 year extreme wind atlas (CC BY 4.0): it is for the sea and the coast (detailed data only within 200 km of the shore), at 50 m height and above. Not a code value and not for inland sites.
- An unofficial IS 875 wind zone GeoJSON on GitHub (no licence): it gives Ahmedabad 44 m/s, but the IS 875 (Part 3):2015 value used in the CurtainWallFrameSizer basis of design is 39 m/s. Its outlines are also coarse (899 points for India) and invalid in places. A wrong value is worse than a missing one, so it is not used.
- No open source was found for the UK map (Figure NA.1 of the UK annex, BSI) or the India map (IS 875 (Part 3):2015 Figure 1, BIS). Both stay typed by hand, or come from your licensed copy.

## Where layer files live

| Folder | For | In git |
| --- | --- | --- |
| `.cache/maps/` | Automatic layers made from open data | no (made again on demand) |
| `data/licensed/maps/` | Maps from a licensed standard (BSI, BIS, DIN, NSAI ... national annexes) for your own use | no (ignored) |
| `data/maps/` | Maps whose licence allows sharing | yes |

Import from the app (Site step, Map layers, Import map layer) or copy a file with a `windcalc` block into one of the folders. Licensed is the default.

## Two kinds

**Zones.** Polygons, each with one value. The site takes the value of the zone it is in.

**Contours.** Lines of equal value. The site takes the nearest line's value and the nearest line with a different value, then either:

- `linear` (default): interpolates by distance, `v = v1 + (v2 - v1) d1 / (d1 + d2)`;
- `upper`: takes the higher of the two.

Geometry uses shapely. Distances are true distances on the ellipsoid: lines are split into short pieces and projected with pyproj into an azimuthal equidistant projection centred on the site.

## Checks it raises

All of these err on the safe side and say so in the issue list:

- Inside two overlapping zones: the higher value is used. Fix the overlap in the layer.
- Within `boundary_km` (default 1 km) of a zone with a higher value: a check to look at the boundary on the original map. A traced boundary is only as good as the tracing.
- Beyond the last contour on that side (for example past the lowest line, toward the coast): the contour's value is used, with a check.
- Farther than `max_gap_km` (default 50 km) from every contour, or outside the `coverage` polygon if the layer has one: missing.
- Two layers fill the same input and disagree: the higher value is used, with a check.

## File format

A GeoJSON FeatureCollection in longitude, latitude (EPSG:4326) with a `windcalc` block:

```json
{
  "type": "FeatureCollection",
  "windcalc": {
    "schema": "windcalc.hazardmap/0.1",
    "id": "uk-na-figure-na1",
    "title": "UK NA Figure NA.1, vb,map",
    "hazard": "wind",
    "kind": "contours",
    "rule": "linear",
    "codes": ["EN1991-1-4/UK"],
    "parameter": "vb_map",
    "unit": "m/s",
    "source": "NA to BS EN 1991-1-4, Figure NA.1, traced from my copy",
    "edition": "the edition of your copy",
    "licence": "licensed standard, own copy"
  },
  "features": [
    {"type": "Feature", "properties": {"value": 22}, "geometry": {"type": "LineString", "coordinates": [[-0.7, 51.33], [0.4, 51.36]]}},
    {"type": "Feature", "properties": {"role": "coverage"}, "geometry": {"type": "Polygon", "coordinates": [[[-8.7, 49.8], [1.8, 49.8], [1.8, 60.9], [-8.7, 60.9], [-8.7, 49.8]]]}}
  ]
}
```

The coordinates above are placeholders, not the real map.

| Field | Meaning |
| --- | --- |
| `id` | File name and key. Lower-case letters, digits, `.`, `-`, `_`. |
| `hazard` | `wind`, `seismic` or `snow`. |
| `kind` | `zones` (Polygon, MultiPolygon) or `contours` (LineString, MultiLineString). |
| `codes` | Code forms the layer serves, for example `EN1991-1-4/UK`. A planned code (such as `IS875-3/IN`) is allowed, so you can trace its map before the module exists. |
| `parameter` | The code input it fills. The import checks that the code has a number input with that key. |
| `source` | Required. Standard, figure, edition, and who traced it. It is shown with every value. |
| `value_field`, `label_field` | Property names for the value (default `value`) and an optional zone name (default `label`). QGIS attribute names work as they are. |
| `rule` | Contours only: `linear` or `upper`. |
| `max_gap_km`, `boundary_km` | Optional limits described above. |

A feature with `"role": "coverage"` is a polygon outlining the area the map covers. Use it for contour maps, so a site just outside the last line but still in the country gets a value, and a site in the next country does not.

## Tracing a map in QGIS (free)

1. Export the wind map figure from your copy of the standard as an image.
2. **Raster, Georeferencer.** Add at least six control points you can find on both (coast features, grid ticks, towns). Use a thin plate spline or second-order polynomial if the map's projection is unknown. If the figure has grid lines from a known grid (for example the British National Grid, EPSG:27700), georeference in that grid.
3. **New layer.** A line layer for contour maps or a polygon layer for zone maps, with a decimal field `value` (and a text field `label` for zone names).
4. **Trace.** Turn on snapping. For zones, turn on topological editing so neighbouring zones share edges with no gaps or overlaps. Add a coverage polygon for contour maps.
5. **Export.** Right-click the layer, Export, Save Features As, GeoJSON, CRS EPSG:4326, coordinate precision 5.
6. **Import** in the app and fill in the form: code, input, unit, kind, and where it came from.

Check a few known places against the printed map after importing. Where the standard also lists values by town (IS 875-3 Annex A does for Indian cities), compare with those.

## Using it from code

The lookup is in `src/windcalc/site/maps.py` (needs the site extras: shapely, pyproj). Notebooks can call it directly; the Rhino script asks the API:

```python
from windcalc.site.maps import lookup_site
lookup_site("EN1991-1-4/UK", 51.5, -0.1167)["values"]  # {"vb_map": {"value": ..., "source": "inferred", ...}}
```

Over HTTP: `POST /api/maps/lookup` with `{"lat", "lon", "code"}`. See [CONTRACT.md](CONTRACT.md).
