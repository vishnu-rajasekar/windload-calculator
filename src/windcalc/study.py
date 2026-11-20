"""A wind study: one code, one site, one massing -> zone pressures and their envelope.

This part never assumes a particular code. It asks the chosen code module for zones on each
rectangular block, turns them into 3D polygons, and builds the envelope: for every patch of
every face, the worst positive and negative net pressure over the four wind directions.

The envelope is what a facade tool needs: CurtainWallFrameSizer asks "what pressure does this
panel see?" and gets the governing value with the direction and zone that caused it.

Result JSON schema: "windcalc.study/0.1" (see docs/CONTRACT.md).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import METHOD_VERSION
from .codes import get_code
from .codes.base import DirectionResult, Zone, ZoneOptions
from .massing import Block, Edit, Mass, rectangular_block, replay
from .values import Issue, Value

SCHEMA = "windcalc.study/0.1"
Point3 = Tuple[float, float, float]


@dataclass
class EnvelopeCell:
    surface: str
    u0: float
    u1: float
    v0: float
    v1: float
    w_max: Optional[float]
    w_min: Optional[float]
    governs_max: str  # e.g. "dir 2 (wind from 180) zone D"
    governs_min: str
    polygon: List[Point3] = field(default_factory=list)


def surface_point(block: Block, surface: str, u: float, v: float) -> Point3:
    if surface == "R":
        ox, oy = block.corners[0]
        ux, uy = block.direction(0)
        nx, ny = block.normal(0)
        return (round(ox + u * ux - v * nx, 4), round(oy + u * uy - v * ny, 4),
                round(block.base_m + block.height_m, 4))
    i = int(surface[1:]) - 1
    px, py = block.corners[i]
    dx, dy = block.direction(i)
    return (round(px + u * dx, 4), round(py + u * dy, 4), round(block.base_m + v, 4))


def rect_polygon(block: Block, surface: str, u0: float, u1: float, v0: float, v1: float) -> List[Point3]:
    """Corners anticlockwise seen from outside the building."""
    return [surface_point(block, surface, *uv) for uv in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]


def _contains(z: Zone, u: float, v: float) -> bool:
    return z.u0 - 1e-6 <= u <= z.u1 + 1e-6 and z.v0 - 1e-6 <= v <= z.v1 + 1e-6


def envelope(block: Block, directions: List[DirectionResult]) -> List[EnvelopeCell]:
    cells: List[EnvelopeCell] = []
    surfaces = ["F1", "F2", "F3", "F4", "R"]
    for s in surfaces:
        zs = [(dr, z) for dr in directions for z in dr.zones if z.surface == s]
        if not zs:
            continue
        us = sorted({round(x, 4) for _, z in zs for x in (z.u0, z.u1)})
        vs = sorted({round(x, 4) for _, z in zs for x in (z.v0, z.v1)})
        for i in range(len(us) - 1):
            for j in range(len(vs) - 1):
                u0, u1, v0, v1 = us[i], us[i + 1], vs[j], vs[j + 1]
                if u1 - u0 < 1e-4 or v1 - v0 < 1e-4:
                    continue
                cu, cv = (u0 + u1) / 2, (v0 + v1) / 2
                best_max: Optional[Tuple[float, str]] = None
                best_min: Optional[Tuple[float, str]] = None
                unknown = False
                for dr, z in zs:
                    if not _contains(z, cu, cv):
                        continue
                    if z.w_max is None or z.w_min is None:
                        unknown = True
                        continue
                    tag = "wind from %03.0f, zone %s" % (dr.wind_from_deg, z.zone)
                    if best_max is None or z.w_max > best_max[0]:
                        best_max = (z.w_max, tag)
                    if best_min is None or z.w_min < best_min[0]:
                        best_min = (z.w_min, tag)
                if unknown:  # a missing direction makes the envelope unknown, not smaller
                    best_max = best_min = None
                cells.append(EnvelopeCell(
                    s, u0, u1, v0, v1,
                    best_max[0] if best_max else None, best_min[0] if best_min else None,
                    best_max[1] if best_max else "missing", best_min[1] if best_min else "missing",
                ))
    merged = _merge(cells)
    for c in merged:
        c.polygon = rect_polygon(block, c.surface, c.u0, c.u1, c.v0, c.v1)
    return merged


def _merge(cells: List[EnvelopeCell]) -> List[EnvelopeCell]:
    """Join neighbouring cells along u, then along v, when their envelope is identical."""

    def same(a: EnvelopeCell, b: EnvelopeCell) -> bool:
        return (a.surface == b.surface and a.w_max == b.w_max and a.w_min == b.w_min
                and a.governs_max == b.governs_max and a.governs_min == b.governs_min)

    out: List[EnvelopeCell] = []
    for c in sorted(cells, key=lambda c: (c.surface, c.v0, c.v1, c.u0)):
        p = out[-1] if out else None
        if p and same(p, c) and abs(p.v0 - c.v0) < 1e-6 and abs(p.v1 - c.v1) < 1e-6 and abs(p.u1 - c.u0) < 1e-6:
            p.u1 = c.u1
        else:
            out.append(EnvelopeCell(**{**asdict(c), "polygon": []}))
    out2: List[EnvelopeCell] = []
    for c in sorted(out, key=lambda c: (c.surface, c.u0, c.u1, c.v0)):
        p = out2[-1] if out2 else None
        if p and same(p, c) and abs(p.u0 - c.u0) < 1e-6 and abs(p.u1 - c.u1) < 1e-6 and abs(p.v1 - c.v0) < 1e-6:
            p.v1 = c.v1
        else:
            out2.append(c)
    return out2


def _hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:16]


def run_study(code_key: str, site: Dict[str, Value], masses: Sequence[Mass],
              edits: Sequence[Edit] = (), options: Optional[ZoneOptions] = None,
              north_deg: float = 90.0, parapet_m: float = 0.0,
              floor_to_floor: float = 3.0) -> Dict[str, Any]:
    """Run the code zone method on every mass. Returns the study as plain JSON-ready data."""
    code = get_code(code_key)
    options = options or ZoneOptions()
    played, edit_log = replay(list(masses), list(edits), floor_to_floor)
    issues: List[Issue] = [Issue("check", s) for s in edit_log]
    if len(played) > 1:
        issues.append(Issue("check", "%d masses are treated one at a time. The code rules do not cover "
                            "shielding or funnelling between them; a CFD study would." % len(played)))
    blocks_out = []
    for m in played:
        block, why = rectangular_block(m, parapet_m)
        if block is None:
            issues.append(Issue("outside_scope", why + ". The code zone method does not cover it; "
                                "it needs CFD or a wind tunnel (roadmap phase 3)."))
            blocks_out.append({"mass_id": m.id, "in_scope": False, "reason": why})
            continue
        dirs = code.block_zones(block, site, options, north_deg)
        for dr in dirs:
            for i in dr.derivation.issues:
                if not any(x.message == i.message for x in issues):
                    issues.append(i)
        outside = sorted({i.message for dr in dirs for i in dr.derivation.issues if i.level == "outside_scope"})
        if outside:
            # Outside the code method: no numbers, so no client (panel query, export) can use them.
            blocks_out.append({"mass_id": m.id, "in_scope": False, "reason": " ".join(outside),
                               "corners": [list(c) for c in block.corners], "base_m": block.base_m,
                               "height_m": block.height_m})
            continue
        blocks_out.append({
            "mass_id": m.id,
            "in_scope": True,
            "corners": [list(c) for c in block.corners],
            "base_m": block.base_m,
            "height_m": block.height_m,
            "faces": [{"id": "F%d" % (i + 1), "length_m": round(block.length(i), 4),
                       "normal": [round(x, 6) for x in block.normal(i)],
                       "facing_deg": round(_facing(block, i, north_deg), 2),
                       "start": list(block.corners[i]), "end": list(block.corners[(i + 1) % 4])}
                      for i in range(4)],
            "directions": [{
                "index": dr.index, "wind_from_deg": dr.wind_from_deg, "windward": dr.windward,
                "b": dr.b, "d": dr.d,
                "steps": [s.to_dict() for s in dr.derivation.steps],
                "zones": [{**z.to_dict(), "polygon": rect_polygon(block, z.surface, z.u0, z.u1, z.v0, z.v1)}
                          for z in dr.zones],
            } for dr in dirs],
            "envelope": [asdict(c) for c in envelope(block, dirs)],
        })
    inputs = {
        "code": code_key,
        "site": {k: v.to_dict() for k, v in site.items()},
        "masses": [m.to_dict() for m in masses],
        "edits": [e.to_dict() for e in edits],
        "options": {"element_area_m2": options.element_area_m2, "cpi": list(options.cpi),
                    "strip_height_m": options.strip_height_m},
        "north_deg": north_deg, "parapet_m": parapet_m, "floor_to_floor": floor_to_floor,
    }
    return {
        "schema": SCHEMA,
        "method_version": METHOD_VERSION,
        "code": {"key": code.key, "title": code.title, "status": code.status},
        "units": {"length": "m", "pressure": "N/m2 (Pa)", "angle": "degrees, compass bearing"},
        "sign": "net pressure w > 0 pushes onto the surface; w < 0 pulls away from it",
        "input_hash": _hash(inputs),
        "inputs": inputs,
        "masses": [m.to_dict() for m in played],
        "blocks": blocks_out,
        "issues": [i.to_dict() for i in issues],
    }


def _facing(block: Block, i: int, north_deg: float) -> float:
    from .codes.base import bearing

    return bearing(*block.normal(i), north_deg=north_deg)


def panel_pressure(study: Dict[str, Any], mass_id: str, surface: str,
                   u0: float, u1: float, v0: float, v1: float) -> Dict[str, Any]:
    """Governing net pressures for a panel (a rectangle on one face): the worst envelope cell
    it touches. This is the call a facade tool makes for each panel."""
    blk = next((b for b in study["blocks"] if b["mass_id"] == mass_id), None)
    if blk is None:
        return {"w_max": None, "w_min": None, "reason": "mass %r not found" % mass_id}
    if not blk.get("in_scope"):
        return {"w_max": None, "w_min": None, "reason": "outside the code method: %s" % blk.get("reason", "")}
    faces = {f["id"]: f["length_m"] for f in blk["faces"]}
    if surface == "R":
        umax, vmax = faces["F1"], faces["F2"]
    elif surface in faces:
        umax, vmax = faces[surface], blk["height_m"]
    else:
        return {"w_max": None, "w_min": None, "reason": "unknown surface %r (F1 to F4 or R)" % surface}
    tol = 1e-6
    if not (u0 < u1 and v0 < v1):
        return {"w_max": None, "w_min": None, "reason": "panel extents must have u0 < u1 and v0 < v1"}
    if u0 < -tol or v0 < -tol or u1 > umax + tol or v1 > vmax + tol:
        return {"w_max": None, "w_min": None, "reason": "panel reaches outside %s (u 0 to %.3f m, v 0 to %.3f m)"
                % (surface, umax, vmax)}
    hits = [c for c in blk["envelope"] if c["surface"] == surface
            and c["u0"] < u1 - 1e-6 and c["u1"] > u0 + 1e-6 and c["v0"] < v1 - 1e-6 and c["v1"] > v0 + 1e-6]
    if not hits:
        return {"w_max": None, "w_min": None, "reason": "panel is not on that surface"}
    if any(c["w_max"] is None for c in hits):
        return {"w_max": None, "w_min": None, "reason": "pressure missing for part of the panel"}
    hi = max(hits, key=lambda c: c["w_max"])
    lo = min(hits, key=lambda c: c["w_min"])
    return {"w_max": hi["w_max"], "w_min": lo["w_min"], "governs_max": hi["governs_max"],
            "governs_min": lo["governs_min"], "cells": len(hits)}
