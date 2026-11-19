# Architecture

## The idea in one picture

```
            web app (React)      Rhino 8 script      CurtainWallFrameSizer      other projects
                  \                   |                      |                       /
                   \             (or in-process)             |                      /
                    +------------  HTTP API  (src/windcalc/api)  ------------------+
                                       |
          +----------------------------+-----------------------------+
          |                            |                             |
   site inference              study + envelope                 code registry
   (src/windcalc/site)         (src/windcalc/study.py)          (src/windcalc/codes)
   public data -> values       masses -> blocks -> zones           EN1991-1-4/CEN
   with sources                -> worst case per patch             EN1991-1-4/UK (partial)
                                       |                           IS875-3 ... (planned)
                               massing (Multitude shape)
                               (src/windcalc/massing.py)
```

Rules that keep it modular:

1. **The core has no dependencies.** `values`, `massing`, `codes`, `study` use the Python standard library and run on Python 3.9, so Rhino 8 can import them directly. Network and raster code lives in `site/`; web code lives in `api/`.
2. **Codes never know about the app.** A code module declares its inputs (`parameters()`), computes a profile (`profile()`) and zones on a rectangular block (`block_zones()`). The web forms are built from `parameters()`, so a new code brings its own fields.
3. **Everything shared lives outside the codes.** Site data, massing, 3D polygons and the envelope over directions work for any code.
4. **Every number says where it came from.** A `Value` is `stated` (typed), `inferred` (public data, dataset named), `assumed` (code default), `derived` (calculated) or `missing`. Missing never becomes zero: a missing input makes dependent pressures missing, and the envelope for that patch missing too.
5. **Outside the method is reported, not approximated.** Non-rectangular plans, free-form solids, h/d above 5, heights above 200 m and similar cases come back as `outside_scope` issues. That is where CFD (phase 3) takes over.

## Massing: the same as Multitude

`Mass` and `Edit` have the same fields and JSON as Multitude's contracts (`backend/multitude/contracts.py`): footprint rings in local metres (x east, y north), `base_m`, `floors`, `height_m`, optional closed mesh `solid`. Changes are `Edit` steps played in order. The core plays `add`, `move`, `rotate`, `storeys`, `outline` and `delete`; other Multitude kinds are refused with a reason. North is given as an angle from +x (90 means +y is north, the Rhino and Multitude default).

A mass that is a rectangle in plan pushed straight up becomes a `Block`. Face `F1` runs from corner 0 to corner 1 (corners anticlockwise from above), and so on. Wall coordinates: `u` along the face, left to right seen from outside; `v` up from the base. Roof coordinates: `u` along F1, `v` inward from F1.

## Adding a code

1. Write a subclass of `WindCode` in `src/windcalc/codes/<code>/`.
2. `parameters()`: list the inputs, with units, defaults (or `None` for "must be given"), and which ones site inference can fill.
3. `profile()` and `block_zones()`: return `ProfileResult` and `DirectionResult` with a `Derivation` (steps with clause references, and issues).
4. Register it in `codes/__init__.py`. Add tests against hand calculations.

A new national annex for EN 1991-1-4 is usually only a new `Annex` in `en1991_1_4/annex.py`.

## Site inference

`site/infer.py` reads, for one point: ground height (Copernicus DEM via Open-Meteo), land cover in twelve 30 degree wedges and four rings out to 2 km (ESA WorldCover, read over HTTP without downloading whole tiles), and the coastline (Natural Earth). Each land cover class has a typical roughness length; each ring's roughness is the log-average; the sector category follows EN 1991-1-4 Annex A.2 (the smoother category within 1 km upwind, within 2 km for the sea). It also flags nearby slopes above 5% (orography may matter) and built-up sectors that could be category IV. Results are cached in `.cache/`.

## Web app

Same component vocabulary and stylesheet as CurtainWallFrameSizer (`web/src/cwfs-base.css` is a copy of its `demo/src/styles.css`; additions in `wind.css` use the same colours and type). Workflow: 01 Site, 02 Wind profile, 03 Massing, 04 Zone pressures, 05 Export. The API owns every number; the app only draws.

## Running inside other tools

- **Rhino 8:** `clients/rhino/windcalc_rhino.py` imports the core directly (no server) for Compute, or bakes a study exported from the web app.
- **CurtainWallFrameSizer:** calls `POST /api/panels` (see CONTRACT.md).
- **Notebooks and scripts:** `from windcalc.study import run_study`.
