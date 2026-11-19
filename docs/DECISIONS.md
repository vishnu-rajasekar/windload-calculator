# Decisions

D1 (2026-11-19). **Python core, no dependencies, Python 3.9 compatible.** It runs in a server, a notebook and inside Rhino 8 (CPython 3.9) without installing anything. The browser does not calculate; it calls the API, as in Multitude.

D2 (2026-11-19). **Codes are modules behind one interface; national annexes are data.** EN 1991-1-4 with CEN recommended values is complete. The UK annex is partial and says so in the app.

D3 (2026-11-19). **No wind maps or licensed charts in the repository.** The user types vb,0 or vb,map. Digitised licensed charts go in `data/licensed/`, ignored by git.

D4 (2026-11-19). **Formulas written here, not taken from a library.** No maintained open-source library covers EN 1991-1-4 qp, zones and national annexes together (the closest, dancergraham/eurocode, MIT, is a small proof of concept). The formulas are short and are checked against hand calculations and Figure 4.2 in the tests.

D5 (2026-11-19). **Massing uses Multitude's Mass and Edit contracts unchanged.** The modelling viewport will be ported from Multitude rather than rebuilt (roadmap phase 2).

D6 (2026-11-19). **Look copied from CurtainWallFrameSizer.** `web/src/cwfs-base.css` is a copy of its stylesheet. If the two tools grow together, move it to a shared package.

D7 (2026-11-19). **Direction rule.** A wind direction normal to a face covers sectors within plus or minus 45 degrees; it uses the smoothest terrain, the largest directional factor and the smallest distance to the sea among them. Conservative and simple; per-sector analysis can replace it later.

D8 (2026-11-19). **Reference heights.** Windward wall strips per Figure 7.4 (strips of height b by default when h > 2b). Side and leeward walls use ze = h (7.2.2(1) NOTE 1 recommended). Roof with parapet uses ze = h + hp (Figure 7.6); flagged for checking.

D9 (2026-11-19). **Terrain from land cover errs on the safe side.** Built-up maps to III, not IV; all water maps to sea if the coastline data fails.
