#! python3
"""Wind calculator in Rhino 8 (Python 3 script editor).

Three commands in one script, chosen at the prompt:

  Export   selected closed solids -> masses JSON (Multitude's Mass shape) for the web app
  Compute  selected solids -> wind zones computed here, inside Rhino, by the windcalc core
           (it uses the standard library only), baked as coloured surfaces
  Bake     a study JSON exported from the web app -> coloured surfaces

A solid that is a plan pushed straight up becomes a footprint, base and height, exactly as in
Multitude. Anything else is kept as a closed mesh; the code zone method reports it as outside
scope rather than guessing.

Set WINDCALC_REPO if this file is not inside the wind-calculator repository.
Units: model units are converted to metres on the way out and back on the way in.
"""

from __future__ import annotations

import json
import math
import os
import sys

import Rhino
import Rhino.Geometry as rg
import System

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
REPO = os.environ.get("WINDCALC_REPO") or os.path.normpath(os.path.join(HERE, "..", ".."))
if os.path.join(REPO, "src") not in sys.path:
    sys.path.insert(0, os.path.join(REPO, "src"))

SCHEMA = "windcalc.massing/0.1 (Multitude Mass/Edit shape)"
LAYER = "Wind"
ZONE_COLORS = {"D": (234, 86, 13), "E": (167, 177, 186), "A": (47, 107, 59), "F": (47, 107, 59),
               "B": (94, 147, 103), "G": (94, 147, 103), "C": (163, 195, 169), "H": (163, 195, 169),
               "I": (220, 230, 222)}


def to_metres(doc) -> float:
    return Rhino.RhinoMath.UnitScale(doc.ModelUnitSystem, Rhino.UnitSystem.Meters)


def north_deg(doc) -> float:
    n = doc.EarthAnchorPoint.ModelNorth
    if n.IsZero:
        return 90.0
    return round(math.degrees(math.atan2(n.Y, n.X)), 6)


# ------------------------------------------------------------------ solids -> masses


def _ring(curve, s: float, tol: float):
    ok, pl = curve.TryGetPolyline()
    if not ok:
        segs = curve.DuplicateSegments()
        if not segs or any(not seg.IsLinear(tol) for seg in segs):
            return None
        pts = [seg.PointAtStart for seg in segs] + [segs[-1].PointAtEnd]
    else:
        pts = list(pl)
    ring = [(round(p.X * s, 6), round(p.Y * s, 6)) for p in pts]
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    area = sum(ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1] for i in range(len(ring) - 1))
    return ring if area > 0 else list(reversed(ring))  # anticlockwise, as in Multitude


def brep_to_mass(brep, mass_id: str, doc) -> dict:
    """A closed Brep as a Multitude Mass: straight extrusion -> footprint/base/height, else mesh."""
    s = to_metres(doc)
    tol = doc.ModelAbsoluteTolerance
    bb = brep.GetBoundingBox(True)
    z0, z1 = bb.Min.Z, bb.Max.Z
    height = (z1 - z0) * s
    bottom = None
    for f in brep.Faces:
        ok, plane = f.TryGetPlane(tol)
        if ok and abs(abs(plane.Normal.Z) - 1) < 1e-6 and abs(plane.Origin.Z - z0) < tol * 10:
            ok_bottom = all(abs(v.Location.Z - z0) < tol * 10 for v in f.DuplicateFace(False).Vertices)
            if ok_bottom:
                bottom = f
                break
    mass = {"id": mass_id, "role": "manual", "base_m": round(z0 * s, 6), "height_m": round(height, 6),
            "floors": max(1, int(round(height / 3.0))), "locked": False, "created_by": "rhino", "solid": None}
    prism = False
    if bottom is not None:
        rings = []
        outer = _ring(bottom.OuterLoop.To3dCurve(), s, tol)
        if outer:
            rings.append(outer)
            for lp in bottom.Loops:
                if lp.LoopType == rg.BrepLoopType.Inner:
                    inner = _ring(lp.To3dCurve(), s, tol)
                    if inner:
                        rings.append(list(reversed(inner)))
            area = rg.AreaMassProperties.Compute(bottom.DuplicateFace(False)).Area
            vol = rg.VolumeMassProperties.Compute(brep).Volume
            prism = abs(vol - area * (z1 - z0)) <= 0.005 * max(vol, 1e-9)
            if prism:
                mass["footprint"] = rings
    if not prism:
        meshes = rg.Mesh.CreateFromBrep(brep, rg.MeshingParameters.Default)
        m = rg.Mesh()
        for part in meshes or []:
            m.Append(part)
        m.Faces.ConvertQuadsToTriangles()
        mass["solid"] = {"vertices": [[round(v.X * s, 6), round(v.Y * s, 6), round(v.Z * s, 6)] for v in m.Vertices],
                         "triangles": [[f.A, f.B, f.C] for f in m.Faces]}
        x0, y0, x1, y1 = bb.Min.X * s, bb.Min.Y * s, bb.Max.X * s, bb.Max.Y * s
        mass["footprint"] = [[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]]  # plan extent, display only
    return mass


def masses_from_objects(objs, doc) -> list:
    out = []
    for i, ob in enumerate(objs):
        geo = ob.Geometry
        brep = geo.ToBrep() if isinstance(geo, rg.Extrusion) else geo
        if not isinstance(brep, rg.Brep) or not brep.IsSolid:
            continue
        name = ob.Attributes.Name or "M%d" % (i + 1)
        out.append(brep_to_mass(brep, name, doc))
    return out


def export_payload(masses: list, doc) -> dict:
    return {"schema": SCHEMA, "units": "m", "north_deg": north_deg(doc), "masses": masses}


# ------------------------------------------------------------------ study -> surfaces


def _layer(doc, name: str) -> int:
    full = "%s::%s" % (LAYER, name)
    idx = doc.Layers.FindByFullPath(full, -1)
    if idx >= 0:
        return idx
    parent = doc.Layers.FindByFullPath(LAYER, -1)
    if parent < 0:
        top = Rhino.DocObjects.Layer()
        top.Name = LAYER
        parent = doc.Layers.Add(top)
    layer = Rhino.DocObjects.Layer()
    layer.Name = name
    layer.ParentLayerId = doc.Layers[parent].Id
    return doc.Layers.Add(layer)


def _ramp(value, low, high):
    """Same sign colours as the web app: green suction, orange pressure, light grey at zero."""
    if value is None:
        return System.Drawing.Color.FromArgb(207, 211, 215)
    zero = (230, 232, 234)
    target, t = ((55, 121, 68), min(1.0, value / low) if low < 0 else 0) if value < 0 else \
        ((234, 86, 13), min(1.0, value / high) if high > 0 else 0)
    c = [int(zero[k] + (target[k] - zero[k]) * t) for k in range(3)]
    return System.Drawing.Color.FromArgb(*c)


def bake_study(study: dict, doc, mode: str = "suction", direction: int = 0) -> int:
    """mode: 'suction' / 'pressure' (envelope over four directions) or 'zones' (one direction)."""
    inv = 1.0 / to_metres(doc)
    names = {"suction": "Envelope suction", "pressure": "Envelope pressure"}
    layer = _layer(doc, names.get(mode, "Zones %d" % direction))
    cells = [c for b in study["blocks"] if b.get("in_scope") for c in b["envelope"]]
    lo = min([c["w_min"] for c in cells if c["w_min"] is not None] or [0])
    hi = max([c["w_max"] for c in cells if c["w_max"] is not None] or [0])
    count = 0
    for b in study["blocks"]:
        if not b.get("in_scope"):
            continue
        items = b["envelope"] if mode in ("suction", "pressure") else b["directions"][direction]["zones"]
        for it in items:
            pts = [rg.Point3d(x * inv, y * inv, z * inv) for x, y, z in it["polygon"]]
            srf = rg.Brep.CreateFromCornerPoints(pts[0], pts[1], pts[2], pts[3], doc.ModelAbsoluteTolerance)
            if srf is None:
                continue
            attr = Rhino.DocObjects.ObjectAttributes()
            attr.LayerIndex = layer
            attr.ColorSource = Rhino.DocObjects.ObjectColorSource.ColorFromObject
            if mode == "zones":
                attr.ObjectColor = System.Drawing.Color.FromArgb(*ZONE_COLORS.get(it["zone"], (207, 211, 215)))
                attr.Name = "%s %s %s" % (b["mass_id"], it["surface"], it["zone"])
                attr.SetUserString("windcalc.zone", it["zone"])
            else:
                attr.ObjectColor = _ramp(it["w_min"] if mode == "suction" else it["w_max"], lo, hi)
                attr.Name = "%s %s envelope" % (b["mass_id"], it["surface"])
                attr.SetUserString("windcalc.governs_max", it["governs_max"])
                attr.SetUserString("windcalc.governs_min", it["governs_min"])
            for key in ("w_max", "w_min"):
                v = it[key]
                attr.SetUserString("windcalc.%s_kPa" % key, "missing" if v is None else "%.4f" % (v / 1000.0))
            attr.SetUserString("windcalc.surface", it["surface"])
            attr.SetUserString("windcalc.mass", b["mass_id"])
            attr.SetUserString("windcalc.code", study["code"]["key"])
            attr.SetUserString("windcalc.input_hash", study["input_hash"])
            doc.Objects.AddBrep(srf, attr)
            count += 1
    doc.Views.Redraw()
    return count


def compute(masses: list, site: dict, doc, code: str = "EN1991-1-4/CEN", element_area: float = 1.0) -> dict:
    """Run the windcalc core here, without a server. site: {key: value} typed by the user."""
    from windcalc.codes.base import ZoneOptions
    from windcalc.massing import Mass
    from windcalc.study import run_study
    from windcalc.values import Value

    vals = {k: Value(v, "", "stated") for k, v in site.items()}
    return run_study(code, vals, [Mass.from_dict(m) for m in masses], (), ZoneOptions(element_area),
                     north_deg(doc))


# ------------------------------------------------------------------ command


def main():
    import Rhino.Input.Custom as ric

    doc = Rhino.RhinoDoc.ActiveDoc
    go = ric.GetOption()
    go.SetCommandPrompt("Wind calculator")
    i_export = go.AddOption("Export")
    go.AddOption("Compute")  # the remaining choice
    i_bake = go.AddOption("Bake")
    if go.Get() != Rhino.Input.GetResult.Option:
        return
    choice = go.OptionIndex()
    if choice == i_bake:
        path = Rhino.UI.OpenFileDialog()
        path.Filter = "Wind study (*.json)|*.json"
        if not path.ShowOpenDialog():
            return
        with open(path.FileName, encoding="utf-8") as f:
            study = json.load(f)
        n = bake_study(study, doc, "suction") + bake_study(study, doc, "pressure")
        print("Baked %d surfaces from %s." % (n, os.path.basename(path.FileName)))
        return
    gs = ric.GetObject()
    gs.SetCommandPrompt("Select closed solids (one mass each)")
    gs.GeometryFilter = Rhino.DocObjects.ObjectType.Brep | Rhino.DocObjects.ObjectType.Extrusion
    gs.GetMultiple(1, 0)
    if gs.CommandResult() != Rhino.Commands.Result.Success:
        return
    masses = masses_from_objects([gs.Object(k).Object() for k in range(gs.ObjectCount)], doc)
    if choice == i_export:
        dlg = Rhino.UI.SaveFileDialog()
        dlg.Filter = "Masses (*.json)|*.json"
        dlg.FileName = "masses.json"
        if not dlg.ShowSaveDialog():
            return
        with open(dlg.FileName, "w", encoding="utf-8") as f:
            json.dump(export_payload(masses, doc), f, indent=1)
        print("Wrote %d masses to %s. Import them in the web app (03 Massing)." % (len(masses), dlg.FileName))
        return
    ok, vb0 = Rhino.Input.RhinoGet.GetNumber("Fundamental basic wind velocity vb,0 from your national annex map (m/s)",
                                              False, 0.0)
    if ok != Rhino.Commands.Result.Success or vb0 <= 0:
        return
    cat = Rhino.Input.RhinoGet.GetString("Terrain category (0, I, II, III, IV)", False, "III")[1] or "III"
    study = compute(masses, {"vb0": vb0, "terrain_category": cat}, doc)
    for issue in study["issues"]:
        print("[%s] %s" % (issue["level"], issue["message"]))
    print("Baked %d surfaces. Study %s." % (bake_study(study, doc, "suction"), study["input_hash"]))


if __name__ == "__main__":
    main()
