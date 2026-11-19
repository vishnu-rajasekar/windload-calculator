# Wind Load Calculator

A wind load calculator built in separate parts, so each part can be reused or swapped:

- **Codes you can choose.** EN 1991-1-4 today, with its recommended values and a partial UK National Annex. Other codes (IS 875-3, other national annexes, ASCE 7) plug in behind the same interface.
- **Site wind from a map.** Pick a point; the tool reads ground height, land cover by wind direction and distance to the sea from free public data, then gives wind speed, turbulence and peak velocity pressure up the height.
- **Zone pressures on a massing.** Masses use Multitude's shape (plans pushed up between two heights). Bring them from Rhino or make a box in the app. The tool gives code zones (walls A to E, flat roof F to I) for four wind directions and the worst case over all four for every part of every face.
- **First user: CurtainWallFrameSizer.** It asks for the governing pressure on each panel. Other projects call the same API.

The look follows CurtainWallFrameSizer. The massing model follows Multitude.

## Run

```sh
uv sync --extra site --extra api          # Python 3.12, once
uv run uvicorn windcalc.api.app:app --port 8010
cd web && npm install && npm run dev       # http://127.0.0.1:5180
```

Tests: `uv run pytest` (core and API). Web type check: `cd web && npm run check`.

The basic wind velocity (vb,0, or vb,map in the UK) is always typed by you from the wind map in your copy of the national annex. Those maps are part of the licensed standard, so the tool does not ship them and never guesses them. See [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

## Parts

| Folder | What it is | Needs |
| --- | --- | --- |
| `src/windcalc/` (core) | values with sources, massing (Multitude shape), code modules, study and envelope | Python standard library only, so it also runs inside Rhino 8 |
| `src/windcalc/codes/` | one module per code; `en1991_1_4/` holds the EN code and its national annexes | core |
| `src/windcalc/site/` | site inference from public data, address search | httpx, numpy, rasterio, shapely, pyshp |
| `src/windcalc/api/` | HTTP API, the one door for every client | FastAPI |
| `web/` | React + TypeScript workspace (map, profiles, 3D zones) | Node 22 |
| `clients/rhino/` | Rhino 8 script: export masses, compute in Rhino, bake results | Rhino 8 |

More: [architecture](docs/ARCHITECTURE.md), [roadmap](docs/ROADMAP.md), [result contract and CurtainWallFrameSizer hookup](docs/CONTRACT.md), [decisions](docs/DECISIONS.md).

## What it does not do yet

- Basic wind velocity maps (licensed; typed by the user).
- UK exposure factors from Figures NA.7 and NA.8 (charts in the licensed NA; the UK path stops at qb until you digitise them).
- Orography (hills): flagged from elevation data, not calculated.
- Pitched, curved or free-form roofs, non-rectangular plans, groups of buildings: reported as outside the code method. These are what the CFD phase is for.
- Structural factor cscd and overall forces: this is a cladding and zone pressure tool for now.
