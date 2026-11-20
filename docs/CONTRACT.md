# Result contract and the CurtainWallFrameSizer hookup

Units: metres, N/m2 (Pa) in results (the web app shows kN/m2), compass bearings in degrees.
Sign: net pressure `w > 0` pushes onto the surface, `w < 0` pulls away from it.

## `POST /api/study` -> `windcalc.study/0.1`

Request: `code`, `values` (site inputs, each `{value, unit, source, note}`), `masses` (Multitude Mass), `edits` (Multitude Edit), `element_area_m2`, `cpi`, `strip_height_m`, `north_deg`, `parapet_m`, `floor_to_floor`.

Response, main fields:

- `input_hash`: hash of every input. A result belongs to the inputs that made it; if the hash changes, older results are out of date.
- `masses`: the masses after edits were played.
- `blocks[]`: one per mass. `in_scope: false` with a `reason` if the code method does not cover it. Otherwise `faces`, `directions[]` (four, each with `wind_from_deg`, `b`, `d`, `steps` and `zones[]`), and `envelope[]`.
- zone: `surface` (F1..F4 or R), `zone` letter, extents `u0 u1 v0 v1`, `ze`, `q` (qp at ze), `cpe10`, `cpe1`, `cpe` (for the element area), `cpi`, `w_max`, `w_min`, `polygon` (3D corners, metres).
- envelope cell: `surface`, extents, `w_max`, `w_min`, `governs_max`, `governs_min` (for example "wind from 270, zone A"), `polygon`.
- `issues[]`: `missing`, `outside_scope`, `check`, `info`, each with a plain message.

## `POST /api/maps/lookup`

Inputs read from map layers at a site, for one code form. Request: `{"lat", "lon", "code"}`. Response: `values` (code input key to `{value, unit, source, note}`, source `inferred` or `missing`), `issues`, and `layers[]` (each layer read, with `how` the value was found). Put the values into a study's `values` unless the user typed their own. `GET /api/maps` lists the layers on the machine. Format: [MAP_LAYERS.md](MAP_LAYERS.md).

## `POST /api/panels` -> `windcalc.panels/0.1`

What CurtainWallFrameSizer calls. Same request as a study, plus:

```json
"panels": [{"id": "P_A_L00_01", "mass_id": "M1", "surface": "F1", "u0": 0, "u1": 1.5, "v0": 0, "v1": 3.6}]
```

Each panel gets `w_max`, `w_min` and the governing direction and zone. A panel that spans several zones takes the worst one (conservative). If any part of it has a missing pressure, its result is missing with a reason. Example request: `examples/panels-request.json`.

### How CWFS would use it (not wired yet)

CWFS currently takes one signed wind pressure for the whole stack (`ModelConfig.wind`, kPa). The hookup:

1. CWFS describes the building face its stack sits on (a box mass, or masses from Rhino) and the stack's position on that face (`u` along the face, `v` up).
2. It sends its panels to `/api/panels` and stores `input_hash` with the returned `w_max` and `w_min` per panel.
3. Load cases W+ and W- become per-panel pressures instead of one number. Any change to wind inputs gives a new hash, and the saved analysis is marked out of date, as CWFS already does for geometry edits.

CWFS's current study is designed to IS 875 (Part 3):2015, not Eurocode. Its numbers should come from an IS 875-3 module, which is planned, not from EN 1991-1-4.
