# Roadmap

Status words: **done** (built and tested), **partial** (built, with named gaps), **next**, **later**.

## Phase 1: site wind from a map (partial)

| Item | Status |
| --- | --- |
| Map, click or search a place, address lookup | done |
| Ground height from public data | done |
| Terrain category per 30 degree sector from land cover, Annex A.2 rule | done, including one smoother area found before averaging (category IV needs building heights; flagged) |
| Distance to the sea, distance across town, per sector | done (coastline good to about 1 km) |
| EN 1991-1-4 profile: vb, cr, Iv, vm, qp, with derivation and clause references | done |
| Profiles charted up the height, as in the Dlubal tool | done |
| Choose the code; forms built from the code's own inputs | done |
| UK National Annex | partial: vb,map, calt, cdir, qb done; ce and ce,T need Figures NA.7 and NA.8 digitised from your licensed copy |
| Wind map layers: zones or contours read at the site, drawn on the map (docs/MAP_LAYERS.md) | done |
| Automatic layers from official open data: France (AREP, Licence Ouverte), Germany (DIBt list per Kreis) | done |
| UK (Figure NA.1) and India (IS 875-3 Figure 1) maps | no open source exists. Next: read them from your licensed PDF copies in `data/licensed/` |
| Coverage page: what the tool can do in each country, by topic | done |
| Open extreme wind dataset (DTU 50 year return wind, CC BY 4.0) as a rough check next to the code value | later, never as the code value |
| Seismic and snow layers | later: same layer format (`hazard: seismic`); needs the seismic code modules first |
| Orography factor co | flagged from slopes; Annex A.3 calculation later |
| Building heights for category IV | later: OSM heights, Overture Maps buildings (the Jifto tool's global source) or the GHSL building height layer |

## Phase 2: zones on a massing (partial)

| Item | Status |
| --- | --- |
| Massing in Multitude's Mass and Edit shape | done |
| Rhino 8: export masses, compute in Rhino, bake coloured zones with user text | done |
| Box masses edited in the web app, kept as Multitude edits | done |
| Walls A to E (Table 7.1, Figures 7.4 and 7.5), flat roof F to I with parapets (Table 7.2) | done |
| Area rule between cpe,1 and cpe,10, both internal pressure cases | done |
| Envelope: worst net pressure per patch over four directions, with the governing direction and zone | done |
| Panel query for CurtainWallFrameSizer (`POST /api/panels`) | done in the API; CWFS side not wired yet |
| Multitude's modelling viewport (Box, ExtrudeCrv, Move, Rotate, gumball, command line) in the web app | next: port `web/src/viewport` from Multitude so the same tools and edit history work here |
| Pitched, hipped and curved roofs (7.2.4 to 7.2.8), canopies, parapet walls (7.4) | later |
| Dominant openings for cpi | later |
| IS 875-3 code module | next. Needs the tables of IS 875 (Part 3):2015 from your licensed copy (k2 values from memory did not match the project sheets, so none are written from memory) |

## Codex review of calculation and app (2026-11-20)

All 18 findings are fixed: 11 serious (inside pressure height, missing inputs becoming numbers, scope over 200 m, panel queries outside a face, German fallback zone, contour line ends, land cover outage read as sea, stale site lookups, site warnings not shown, terrain averaging, out-of-date results) and 7 minor (one sector cleared, duplicate mass names, profile height reset, 3D memory, north arrow, keyboard zone selection, phone trays). Each fix in the calculation, map and terrain code has a test; the pressure fixes are checked against hand calculations.

## Phase 3: CFD where the code stops (later)

Use when a massing is outside the code method (L or U plans, towers on podiums, groups of buildings, free-form solids).

- Solver: OpenFOAM steady RANS (simpleFoam, k-epsilon or k-omega SST) with an atmospheric boundary layer inlet matched to the same terrain category and qp profile as the code module, so the two can be compared.
- Mesh: snappyHexMesh around the Multitude massing; domain sizes from the AIJ and COST 732 guidelines.
- Output: cp on every face, turned into the same zone and envelope contract as the code path, so clients do not change.
- Checks before trusting it: run a cube and a rectangular block and compare with the code zones and with a published wind tunnel dataset (for example the Tokyo Polytechnic University aerodynamic database, which is free for research use). Peak cp from steady RANS is not a peak: say so, and use gust factors or LES for cladding peaks.
- A web-based solver like the Jifto tool is a possible quick look; the engineering result should come from the validated OpenFOAM path.
