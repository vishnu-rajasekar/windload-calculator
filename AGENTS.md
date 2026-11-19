# Working rules for this repository

These apply to Claude, Codex and any other assistant.

- Write plainly: short sentences, everyday words, no em dashes. Never use the word "provenance"; say "source" or "where it came from".
- Read README.md, docs/ARCHITECTURE.md, docs/ROADMAP.md and docs/DECISIONS.md before changing anything.
- Keep the core (`src/windcalc/` except `site/` and `api/`) on the Python standard library and Python 3.9 syntax, so Rhino 8 can import it. Check with: `uv run --no-project --python 3.9 python -c "import sys; sys.path.insert(0,'src'); import windcalc.study"`.
- Codes are modules behind `codes/base.py`. Never let the app, API or study code assume a particular code.
- Massing stays in Multitude's Mass and Edit shape. Do not invent a second massing format.
- The web app's look follows CurtainWallFrameSizer (`web/src/cwfs-base.css` is a copy of its stylesheet). New styles use the same tokens.
- Numbers: every value carries its source. Missing stays missing, never zero. Outside the code method is an `outside_scope` issue, never an approximation. Check formulas against hand calculations in tests.
- Never add wind maps or charts from licensed standards to the repository. User-digitised chart data lives in `data/licensed/` (ignored by git).
- Do not edit CurtainWallFrameSizer or Multitude from here. Hand over a note with the contract (docs/CONTRACT.md) instead.
- Rhino: never add objects to a user's open document when testing. Use `Rhino.RhinoDoc.CreateHeadless(None)` and dispose it.
- Run `uv run pytest`, `uv run ruff check src tests clients` and `cd web && npm run check` before calling work done.
