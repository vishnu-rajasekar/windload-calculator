# Decisions

D1 (2026-11-19). **Python core, no dependencies, Python 3.9 compatible.** It runs in a server, a notebook and inside Rhino 8 (CPython 3.9) without installing anything. The browser does not calculate; it calls the API, as in Multitude.

D2 (2026-11-19). **Codes are modules behind one interface; national annexes are data.** EN 1991-1-4 with CEN recommended values is complete. The UK annex is partial and says so in the app.

D3 (2026-11-19). **No wind maps or licensed charts in the repository.** The user types vb,0 or vb,map. Digitised licensed charts go in `data/licensed/`, ignored by git.

D4 (2026-11-19). **Formulas written here, not taken from a library.** No maintained open-source library covers EN 1991-1-4 qp, zones and national annexes together (the closest, dancergraham/eurocode, MIT, is a small proof of concept). The formulas are short and are checked against hand calculations and Figure 4.2 in the tests.

D5 (2026-11-19). **Massing uses Multitude's Mass and Edit contracts unchanged.** The modelling viewport will be ported from Multitude rather than rebuilt (roadmap phase 2).

D6 (2026-11-19). **Look copied from CurtainWallFrameSizer.** `web/src/cwfs-base.css` is a copy of its stylesheet. If the two tools grow together, move it to a shared package.

D7 (2026-11-19). **Direction rule.** A wind direction normal to a face covers sectors within plus or minus 45 degrees; it uses the smoothest terrain, the largest directional factor and the smallest distance to the sea among them. Conservative and simple; per-sector analysis can replace it later.

D8 (2026-11-19). **Reference heights.** Windward wall strips per Figure 7.4 (strips of height b by default when h > 2b). Side and leeward walls use ze = h (7.2.2(1) NOTE 1 recommended). Roof with parapet uses ze = h + hp (Figure 7.6); flagged for checking. Inside pressure uses qp at the building top (h, or h + hp) for every zone, because 7.2.9(7) asks for the largest reference height of the openings and openings are not known (changed 2026-11-20 after the Codex review; before, each zone used its own height, which understated net pressure on low strips).

D9 (2026-11-19). **Terrain from land cover errs on the safe side.** Built-up maps to III, not IV; all water maps to sea if the coastline data fails.

D10 (2026-11-20). **Map layers give code inputs at a site; codes do not know about maps.** One GeoJSON format with a `windcalc` block for wind, seismic and snow. A layer names the code forms it serves and the input it fills, so a new code needs no map code and a new map needs no code change. Values read from a layer are `inferred` and name the layer; typed values win. D3 still holds: layers traced from licensed standards live in `data/licensed/maps/`, out of git. The lookup is in the core, so Rhino can use it.

D12 (2026-11-20). **Map geometry uses libraries.** At the user's request the lookup moved from a hand-written standard-library module to `site/maps.py` with shapely and pyproj. The core stays dependency-free; map lookups are site data, like terrain, and Rhino gets them through the API.

D13 (2026-11-20). **Automatic layers only from official or openly licensed sources, checked against known values.** France (AREP, Licence Ouverte 2.0) and Germany (DIBt's own list) are made automatically. An unofficial India GeoJSON was rejected because it gives Ahmedabad 44 m/s where the IS 875 value is 39 m/s. Climate data (DTU, ERA5) is not used for code inputs: it is not the code value and runs low over land.

D11 (2026-11-20). **Map lookup errs on the safe side and says so.** Overlapping zones or disagreeing layers give the higher value; a site within 1 km of a higher zone, or beyond the last contour, raises a check; a site off the map stays missing, never the nearest value.

D14 (2026-11-20). **Terrain: one smoother area is found before averaging.** Averaging land cover over a ring can hide a park, a lake or a river among buildings (Codex review: 80% built-up and 20% cropland averages to III, where II gives about 38% more pressure). So each sector is also searched, spot by spot, for one connected area of smoother land covering at least 10% of the sector within 1 km upwind (within 2 km for the sea). If there is one, its category is used and a check says so. Smaller or scattered areas are ignored, as Annex A.2 allows for areas under 10%. "The area under consideration" is read as the sector's wedge out to that distance; the check asks the engineer to confirm on an aerial photo.

D15 (2026-11-20). **Results are tied to the inputs that made them.** The app keeps, with each study and profile, the inputs that produced it. While a new result is on its way the old one fades and says "updating"; if the calculation fails, it says "out of date" with the reason. Export only works for a study that matches the inputs on screen.
