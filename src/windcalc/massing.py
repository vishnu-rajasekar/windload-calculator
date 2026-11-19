"""Massing in the same shape as Multitude: masses are plans pushed up between two heights.

A mass here has the same fields and JSON as Multitude's `Mass` (backend/multitude/contracts.py):
footprint rings in local metres (x east, y north), base_m, floors, height_m, and an optional
closed mesh for shapes that are not straight extrusions. Changes are kept as `Edit` steps and
played in order, as in Multitude, so a massing made there (or baked from Rhino) can be read
here without conversion.

This module uses the standard library only, so it runs inside Rhino 8's Python as well.
Only the edit kinds the wind calculator needs are played here: add, move, rotate, storeys,
outline and delete. Other Multitude kinds are refused with a plain reason, not ignored.

The code rules for wind zones cover a rectangular block. `rectangular_block` says whether a
mass is one, and if not, why not; such a mass is outside the code method (see docs/ROADMAP.md,
phase 3: CFD).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

Point = Tuple[float, float]
Ring = List[Point]

SCHEMA = "windcalc.massing/0.1 (Multitude Mass/Edit shape)"
TOL = 0.01  # metres
ANGLE_TOL_DEG = 0.5
DEFAULT_FLOOR_TO_FLOOR = 3.0


@dataclass
class SolidMesh:
    vertices: List[Tuple[float, float, float]]
    triangles: List[Tuple[int, int, int]]


@dataclass
class Mass:
    id: str
    role: str = "manual"  # Multitude roles: wing, bar, connector, manual
    footprint: List[Ring] = field(default_factory=list)  # outer ring first, then holes
    base_m: float = 0.0
    floors: int = 1
    height_m: float = 3.0
    locked: bool = False
    created_by: str = "add"
    solid: Optional[SolidMesh] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "Mass":
        solid = d.get("solid")
        return Mass(
            id=str(d["id"]),
            role=d.get("role", "manual"),
            footprint=[[(float(x), float(y)) for x, y in ring] for ring in d.get("footprint", [])],
            base_m=float(d.get("base_m", 0.0)),
            floors=int(d.get("floors", 1)),
            height_m=float(d["height_m"]),
            locked=bool(d.get("locked", False)),
            created_by=d.get("created_by", "import"),
            solid=SolidMesh(**solid) if solid else None,
        )


@dataclass
class Edit:
    id: str
    kind: str
    targets: List[str] = field(default_factory=list)
    params: Dict[str, Any] = field(default_factory=dict)
    note: str = ""
    enabled: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class EditError(ValueError):
    pass


# ------------------------------------------------------------------ plan helpers


def _open(ring: Ring) -> Ring:
    pts = [(float(x), float(y)) for x, y in ring]
    if len(pts) > 1 and _close(pts[0], pts[-1]):
        pts = pts[:-1]
    return pts


def _close(a: Point, b: Point, tol: float = TOL) -> bool:
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def signed_area(ring: Ring) -> float:
    pts = _open(ring)
    s = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        s += x1 * y2 - x2 * y1
    return s / 2.0


def centroid(ring: Ring) -> Point:
    pts = _open(ring)
    a = signed_area(pts)
    if abs(a) < 1e-12:
        n = len(pts)
        return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n)
    cx = cy = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        c = x1 * y2 - x2 * y1
        cx += (x1 + x2) * c
        cy += (y1 + y2) * c
    return (cx / (6 * a), cy / (6 * a))


def _drop_collinear(pts: Ring) -> Ring:
    out = list(pts)
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            if abs(cross) <= TOL * max(1.0, math.dist(a, c)):
                del out[i]
                changed = True
                break
    return out


def rectangle(x: float, y: float, width: float, depth: float, angle_deg: float = 0.0) -> Ring:
    """A closed anticlockwise rectangle from one corner, turned about that corner."""
    t = math.radians(angle_deg)
    ux, uy = math.cos(t), math.sin(t)
    vx, vy = -uy, ux
    pts = [(x, y), (x + width * ux, y + width * uy),
           (x + width * ux + depth * vx, y + width * uy + depth * vy), (x + depth * vx, y + depth * vy)]
    pts = [(round(px, 6), round(py, 6)) for px, py in pts]
    return pts + [pts[0]]


# ------------------------------------------------------------------ edits (Multitude subset)

PLAYED_KINDS = ("add", "move", "rotate", "storeys", "outline", "delete")


def _rotate_ring(ring: Ring, angle_deg: float, ox: float, oy: float) -> Ring:
    t = math.radians(angle_deg)
    c, s = math.cos(t), math.sin(t)
    return [(round(ox + (x - ox) * c - (y - oy) * s, 6), round(oy + (x - ox) * s + (y - oy) * c, 6))
            for x, y in ring]


def apply_edit(masses: List[Mass], e: Edit, ftf: float = DEFAULT_FLOOR_TO_FLOOR) -> List[Mass]:
    p = e.params
    if e.kind not in PLAYED_KINDS:
        raise EditError("edit kind %r is a Multitude edit this calculator does not play yet" % e.kind)
    if e.kind == "add":
        floors = int(p.get("floors", 1))
        if floors < 1:
            raise EditError("a mass needs at least one storey")
        height = float(p.get("height_m", floors * ftf))
        mid = str(p.get("mass_id") or e.id)
        if any(m.id == mid for m in masses):
            raise EditError("mass id %r already exists" % mid)
        rings = [[(float(x), float(y)) for x, y in r] for r in p["footprint"]]
        base = float(p.get("base_m", int(p.get("base_storeys", 0)) * ftf))
        return masses + [Mass(mid, "manual", rings, base, floors, height, created_by="add")]
    hit = [m for m in masses if m.id in e.targets]
    if not hit:
        raise EditError("its mass no longer exists (%s)" % (", ".join(e.targets) or "nothing selected"))
    out: List[Mass] = []
    for m in masses:
        if m.id not in e.targets:
            out.append(m)
            continue
        if e.kind == "delete":
            continue
        n = Mass(**{**asdict(m), "solid": m.solid})
        if e.kind == "move":
            dx, dy = float(p.get("dx", 0)), float(p.get("dy", 0))
            n.footprint = [[(x + dx, y + dy) for x, y in r] for r in m.footprint]
            n.base_m = m.base_m + int(p.get("dstoreys", 0)) * ftf + float(p.get("dz", 0))
        elif e.kind == "rotate":
            if "ox" in p:
                ox, oy = float(p["ox"]), float(p["oy"])
            else:
                ox, oy = centroid(m.footprint[0])
            n.footprint = [_rotate_ring(r, float(p.get("angle", 0)), ox, oy) for r in m.footprint]
        elif e.kind == "storeys":
            floors = int(p["floors"]) if "floors" in p else m.floors + int(p.get("delta", 0))
            if floors < 1:
                raise EditError("a mass needs at least one storey")
            n.floors = floors
            n.height_m = float(p.get("height_m", floors * ftf))
        elif e.kind == "outline":
            n.footprint = [[(float(x), float(y)) for x, y in r] for r in p["footprint"]]
        if n.solid is not None and e.kind != "delete":
            raise EditError("%s is a free-form solid; edit it in Multitude or Rhino" % m.id)
        out.append(n)
    return out


def replay(base: List[Mass], edits: List[Edit], ftf: float = DEFAULT_FLOOR_TO_FLOOR
           ) -> Tuple[List[Mass], List[str]]:
    """Play edits in order. An edit that cannot apply is skipped and its reason kept."""
    masses = list(base)
    log: List[str] = []
    for e in edits:
        if not e.enabled:
            continue
        try:
            masses = apply_edit(masses, e, ftf)
        except EditError as err:
            log.append("%s (%s) not applied: %s" % (e.id, e.kind, err))
    return masses, log


# ------------------------------------------------------------------ code-method shapes


@dataclass
class Block:
    """A mass that is a rectangle in plan pushed straight up: what the code zone rules cover.

    Corners run anticlockwise seen from above. Face i runs from corner i to corner i+1;
    its outward normal points to the right of that direction.
    """

    mass_id: str
    corners: List[Point]  # 4 corners, anticlockwise
    base_m: float
    height_m: float  # from base to roof level
    parapet_m: float = 0.0

    def edge(self, i: int) -> Tuple[Point, Point]:
        return self.corners[i % 4], self.corners[(i + 1) % 4]

    def length(self, i: int) -> float:
        a, b = self.edge(i)
        return math.dist(a, b)

    def direction(self, i: int) -> Point:
        a, b = self.edge(i)
        L = math.dist(a, b)
        return ((b[0] - a[0]) / L, (b[1] - a[1]) / L)

    def normal(self, i: int) -> Point:
        dx, dy = self.direction(i)
        return (dy, -dx)


def rectangular_block(m: Mass, parapet_m: float = 0.0) -> Tuple[Optional[Block], str]:
    """The mass as a Block, or None and the reason it is outside the code zone method."""
    if m.solid is not None:
        return None, "%s is a free-form solid, not a plan pushed straight up" % m.id
    if not m.footprint:
        return None, "%s has no footprint" % m.id
    if len(m.footprint) > 1:
        return None, "%s has a courtyard or hole in plan" % m.id
    pts = _drop_collinear(_open(m.footprint[0]))
    if len(pts) != 4:
        return None, "%s is not rectangular in plan (%d corners)" % (m.id, len(pts))
    if signed_area(pts) < 0:
        pts = list(reversed(pts))
    for i in range(4):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % 4]
        v1 = (a[0] - b[0], a[1] - b[1])
        v2 = (c[0] - b[0], c[1] - b[1])
        cosang = (v1[0] * v2[0] + v1[1] * v2[1]) / (math.hypot(*v1) * math.hypot(*v2))
        if abs(math.degrees(math.acos(max(-1.0, min(1.0, cosang)))) - 90.0) > ANGLE_TOL_DEG:
            return None, "%s has a corner that is not square" % m.id
    if m.height_m <= 0:
        return None, "%s has no height" % m.id
    return Block(m.id, pts, m.base_m, m.height_m, parapet_m), ""


def box_mass(mass_id: str, x: float, y: float, width: float, depth: float, height: float,
             angle_deg: float = 0.0, ftf: float = DEFAULT_FLOOR_TO_FLOOR) -> Mass:
    floors = max(1, int(round(height / ftf)))
    return Mass(mass_id, "manual", [rectangle(x, y, width, depth, angle_deg)], 0.0, floors, height)
