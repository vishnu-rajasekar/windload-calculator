# Roadmap

Status words: **done** (built and tested), **partial** (built, with named gaps), **next**, **later**.

## Phase 1: site wind from a map (partial)

| Item | Status |
| --- | --- |
| Map, click or search a place, address lookup | done |
| Ground height from public data | done |
| Terrain category per 30 degree sector from land cover, Annex A.2 rule | done (category IV needs building heights; flagged) |
| Distance to the sea, distance across town, per sector | done (coastline good to about 1 km) |
| EN 1991-1-4 profile: vb, cr, Iv, vm, qp, with derivation and clause references | done |
| Profiles charted up the height, as in the Dlubal tool | done |
| Choose the code; forms built from the code's own inputs | done |
| UK National Annex | partial: vb,map, calt, cdir, qb done; ce and ce,T need Figures NA.7 and NA.8 digitised from your licensed copy |
| Basic wind velocity maps | not shipped: licensed. Option later: an open extreme wind dataset as a sanity check only, never as the code value |
| Orography factor co | flagged from slopes; Annex A.3 calculation later |
| Building heights for category IV | later: OSM heights or GHSL building height layer |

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
| IS 875-3 code module | next if CWFS's live project needs it (it is designed to IS 875-3) |

## Phase 3: CFD where the code stops (later)

Use when a massing is outside the code method (L or U plans, towers on podiums, groups of buildings, free-form solids).

- Solver: OpenFOAM steady RANS (simpleFoam, k-epsilon or k-omega SST) with an atmospheric boundary layer inlet matched to the same terrain category and qp profile as the code module, so the two can be compared.
- Mesh: snappyHexMesh around the Multitude massing; domain sizes from the AIJ and COST 732 guidelines.
- Output: cp on every face, turned into the same zone and envelope contract as the code path, so clients do not change.
- Checks before trusting it: run a cube and a rectangular block and compare with the code zones and with a published wind tunnel dataset (for example the Tokyo Polytechnic University aerodynamic database, which is free for research use). Peak cp from steady RANS is not a peak: say so, and use gust factors or LES for cladding peaks.
- A web-based solver like the Jifto tool is a possible quick look; the engineering result should come from the validated OpenFOAM path.
