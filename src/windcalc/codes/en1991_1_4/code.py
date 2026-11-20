"""EN 1991-1-4 wind actions: velocity profile and zone pressures on rectangular blocks.

Clause references are to EN 1991-1-4:2005+A1:2010. The formulas are implemented from the
published expressions; the tables are the recommended values. The national annex in use
(`annex.py`) can replace any of them.

Scope of this module (anything else is reported as outside scope, not approximated):
  - flat terrain, or a stated orography factor co (Annex A.3 is not automated)
  - buildings with rectangular plan and flat roof (7.2.2 walls, 7.2.3 flat roofs)
  - quasi-static pressures for cladding and local elements: cscd is not applied
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

from ...massing import Block
from ...values import Derivation, Value
from ..base import (
    DirectionResult,
    Param,
    ProfileResult,
    WindCode,
    Zone,
    ZoneOptions,
    area_cpe,
    bearing,
    interp,
    sector_values,
    sectors_near,
)
from .annex import CEN, TERRAIN_ORDER, Annex, chart_lookup, load_licensed

REF = "EN 1991-1-4"
ZMAX = 200.0


def _cprob(p: float, k: float, n: float) -> float:
    """Expression (4.2)."""
    return ((1 - k * math.log(-math.log(1 - p))) / (1 - k * math.log(-math.log(0.98)))) ** n


class EN1991_1_4(WindCode):
    id = "EN1991-1-4"

    def __init__(self, annex: Annex = CEN):
        self.a = annex
        self.annex = annex.code
        self.title = annex.title
        self.status = annex.status
        self.notes = annex.notes

    # ------------------------------------------------------------------ inputs

    def parameters(self) -> List[Param]:
        common_tail = [
            Param("cseason", "Seasonal factor", "c_season", "-", "number", 1.0,
                  group="Coefficients", help="4.2(2)P NOTE 3. 1.0 unless the structure is temporary."),
            Param("p_annual", "Annual probability of exceedance", "p", "-", "number", 0.02,
                  group="Coefficients", help="0.02 is a 50 year return period (cprob = 1.0)."),
        ]
        if self.a.method == "uk":
            return [
                Param("vb_map", "Fundamental basic wind velocity before altitude correction",
                      "v_b,map", "m/s", "number", None, group="Wind velocity",
                      help="Figure NA.1 of your UK National Annex: typed, or read from a map layer traced from it."),
                Param("altitude_m", "Site altitude above mean sea level", "A", "m", "number", None,
                      group="Location", inferable=True),
                Param("terrain_uk", "Terrain by direction", "", "", "sectors", None,
                      choices=["sea", "country", "town"], group="Terrain", inferable=True,
                      help="Upwind terrain in each 30 degree sector."),
                Param("shore_km", "Distance upwind to the shoreline", "", "km", "sectors", None,
                      group="Terrain", inferable=True),
                Param("town_km", "Distance upwind inside town terrain", "", "km", "sectors", None,
                      group="Terrain", inferable=True),
                Param("hdis_m", "Displacement height", "h_dis", "m", "number", 0.0,
                      group="Terrain", help="Annex A.5. 0 unless sheltering buildings are close."),
                Param("cdir", "Directional factor", "c_dir", "-", "sectors", self.a.cdir_default,
                      group="Coefficients", help="Table NA.1. Use 1.0 in all sectors to ignore direction."),
            ] + common_tail
        return [
            Param("vb0", "Fundamental basic wind velocity", "v_b,0", "m/s", "number", None,
                  group="Wind velocity",
                  help="The national annex wind map at the site: typed, or read from a map layer traced from it."),
            Param("terrain_category", "Terrain category by direction", "", "", "sectors", None,
                  choices=list(TERRAIN_ORDER), group="Terrain", inferable=True,
                  help="Table 4.1, one value per 30 degree upwind sector."),
            Param("co", "Orography factor", "c_o", "-", "number", 1.0, group="Coefficients",
                  help="4.3.3 and Annex A.3. 1.0 on flat ground; hills and escarpments raise it."),
            Param("cdir", "Directional factor", "c_dir", "-", "sectors", 1.0, group="Coefficients"),
        ] + common_tail

    def defaults(self) -> Dict[str, Value]:
        out: Dict[str, Value] = {}
        for p in self.parameters():
            if p.default is None:
                out[p.key] = Value(None, p.unit, "missing")
            else:
                out[p.key] = Value(p.default, p.unit, "assumed", "code default")
        return out

    # ------------------------------------------------------------------ one height

    def _get(self, site: Dict[str, Value], key: str) -> Optional[Value]:
        v = site.get(key)
        if v is None:
            v = self.defaults().get(key)
        return v

    def _num(self, site, key, d: Optional[Derivation], label: str) -> Optional[float]:
        v = self._get(site, key)
        if v is None or v.missing:
            if d is not None:
                d.issue("missing", "%s is needed and has not been given." % label)
            return None
        return float(v.value)

    def _sectors(self, site, key, wind_from: Optional[float]) -> Optional[List[Any]]:
        vals = sector_values(self._get(site, key))
        if vals is None:
            return None
        idx = sectors_near(wind_from) if wind_from is not None else list(range(12))
        picked = [vals[i] for i in idx]
        if any(v is None or v == "" for v in picked):
            return None  # a cleared sector is missing; dependent results are missing too
        return picked

    def point(self, site: Dict[str, Value], z: float, wind_from: Optional[float] = None,
              d: Optional[Derivation] = None) -> Dict[str, Optional[float]]:
        """Velocity and pressure at height z above ground for one wind direction (None = the most
        onerous over all directions). Adds derivation steps to d when given."""
        if self.a.method == "uk":
            return self._point_uk(site, z, wind_from, d)
        return self._point_cen(site, z, wind_from, d)

    def _common_vb(self, site, vb0: Optional[float], wind_from, d) -> Optional[float]:
        cdirs = self._sectors(site, "cdir", wind_from)
        cdir = max(float(c) for c in cdirs) if cdirs else None
        if cdir is None and d is not None:
            d.issue("missing", "Directional factor c_dir is needed in every sector considered.")
        cseason = self._num(site, "cseason", d, "Seasonal factor")
        p = self._num(site, "p_annual", d, "Annual probability")
        cprob = _cprob(p, self.a.k_prob, self.a.n_prob) if p is not None else None
        if d is not None:
            src, ssrc = self._get(site, "cdir"), self._get(site, "cseason")
            d.add("c_dir", "Directional factor", cdir, "-",
                  "max over sectors within +-45 deg" if wind_from is not None else "max over all sectors",
                  "%s 4.2(2)P" % REF, src.source if src else "missing")
            d.add("c_season", "Seasonal factor", cseason, "-", "", "%s 4.2(2)P" % REF,
                  ssrc.source if ssrc else "missing")
            d.add("c_prob", "Probability factor", round(cprob, 4) if cprob is not None else None, "-",
                  "((1 - K ln(-ln(1-p))) / (1 - K ln(-ln(0.98))))^n, K=%g n=%g p=%s"
                  % (self.a.k_prob, self.a.n_prob, "%g" % p if p is not None else "missing"),
                  "%s Expression (4.2)" % REF)
        if vb0 is None or cdir is None or cseason is None or cprob is None:
            return None
        vb = cdir * cseason * cprob * vb0
        if d is not None:
            d.add("v_b", "Basic wind velocity", round(vb, 3), "m/s", "c_dir c_season c_prob v_b,0",
                  "%s Expression (4.1)" % REF)
        return vb

    def _point_cen(self, site, z, wind_from, d) -> Dict[str, Optional[float]]:
        out: Dict[str, Optional[float]] = {"vb": None, "vm": None, "iv": None, "qp": None, "qb": None}
        vb0 = self._num(site, "vb0", d, "Fundamental basic wind velocity v_b,0")
        if d is not None and vb0 is not None:
            d.add("v_b,0", "Fundamental basic wind velocity", vb0, "m/s", "", "National annex map",
                  self._get(site, "vb0").source)
        vb = self._common_vb(site, vb0, wind_from, d)
        cats = self._sectors(site, "terrain_category", wind_from)
        if not cats:
            if d is not None:
                d.issue("missing", "Terrain category is needed (Table 4.1).")
            return out
        cat = min((str(c) for c in cats), key=TERRAIN_ORDER.index)
        z0, zmin = self.a.terrain[cat]
        co = self._num(site, "co", d, "Orography factor")
        if co is None:
            return out
        kr = 0.19 * (z0 / 0.05) ** 0.07
        zz = max(z, zmin)
        cr = kr * math.log(zz / z0)
        iv = self.a.k_i / (co * math.log(zz / z0))
        out["iv"] = iv
        if d is not None:
            tsrc = self._get(site, "terrain_category")
            d.add("TC", "Terrain category (smoothest upwind)", None, "", "category %s" % cat,
                  "%s Table 4.1, Annex A.2" % REF, tsrc.source if tsrc else "missing")
            d.add("z_0", "Roughness length", z0, "m", "", "%s Table 4.1" % REF, "assumed")
            d.add("z_min", "Minimum height", zmin, "m", "", "%s Table 4.1" % REF, "assumed")
            d.add("k_r", "Terrain factor", round(kr, 4), "-", "0.19 (z0/z0,II)^0.07",
                  "%s Expression (4.5)" % REF)
            d.add("c_r(z)", "Roughness factor at z = %.2f m" % z, round(cr, 4), "-",
                  "k_r ln(max(z, z_min)/z0)", "%s Expression (4.4)" % REF)
            d.add("c_o(z)", "Orography factor", co, "-", "", "%s 4.3.3" % REF,
                  self._get(site, "co").source)
            d.add("I_v(z)", "Turbulence intensity", round(iv, 4), "-", "k_I / (c_o ln(z/z0))",
                  "%s Expression (4.7)" % REF)
            if z > ZMAX:
                d.issue("outside_scope", "Height %.0f m is above z_max = 200 m (Table 4.1)." % z, REF)
        if vb is None:
            return out
        vm = cr * co * vb
        qp = (1 + 7 * iv) * 0.5 * self.a.rho * vm * vm
        qb = 0.5 * self.a.rho * vb * vb
        out.update(vb=vb, vm=vm, qp=qp, qb=qb)
        if d is not None:
            d.add("v_m(z)", "Mean wind velocity", round(vm, 3), "m/s", "c_r c_o v_b",
                  "%s Expression (4.3)" % REF)
            d.add("q_b", "Basic velocity pressure", round(qb, 1), "N/m2", "0.5 rho v_b^2, rho = %g" % self.a.rho,
                  "%s Expression (4.10)" % REF)
            d.add("q_p(z)", "Peak velocity pressure", round(qp, 1), "N/m2",
                  "(1 + 7 I_v) 0.5 rho v_m^2", "%s Expression (4.8)" % REF)
            d.add("c_e(z)", "Exposure factor", round(qp / qb, 4), "-", "q_p / q_b", "%s Expression (4.9)" % REF)
        return out

    def _point_uk(self, site, z, wind_from, d) -> Dict[str, Optional[float]]:
        out: Dict[str, Optional[float]] = {"vb": None, "vm": None, "iv": None, "qp": None, "qb": None}
        vb_map = self._num(site, "vb_map", d, "v_b,map from Figure NA.1")
        alt = self._num(site, "altitude_m", d, "Site altitude A")
        if vb_map is None or alt is None:
            self._common_vb(site, None, wind_from, d)
            return out
        calt = 1 + 0.001 * alt if z <= 10 else 1 + 0.001 * alt * (10.0 / z) ** 0.2
        vb0 = vb_map * calt
        if d is not None:
            d.add("v_b,map", "Basic wind velocity from map", vb_map, "m/s", "", "UK NA Figure NA.1",
                  self._get(site, "vb_map").source)
            d.add("A", "Site altitude", alt, "m", "", "", self._get(site, "altitude_m").source)
            d.add("c_alt", "Altitude factor", round(calt, 4), "-",
                  "1 + 0.001 A" if z <= 10 else "1 + 0.001 A (10/z)^0.2", "UK NA Expression (NA.2)")
            d.add("v_b,0", "Fundamental basic wind velocity", round(vb0, 3), "m/s", "v_b,map c_alt",
                  "UK NA Expression (NA.1)")
        vb = self._common_vb(site, vb0, wind_from, d)
        if vb is None:
            return out
        qb = 0.5 * self.a.rho * vb * vb
        out.update(vb=vb, qb=qb)
        if d is not None:
            d.add("q_b", "Basic velocity pressure", round(qb, 1), "N/m2", "0.613 v_b^2", "UK NA.2.18")
        types = self._sectors(site, "terrain_uk", wind_from)
        shores = self._sectors(site, "shore_km", wind_from)
        towns = self._sectors(site, "town_km", wind_from)
        hdis = self._num(site, "hdis_m", d, "Displacement height")
        if hdis is None:
            return out
        if not types or not shores:
            if d is not None:
                d.issue("missing", "Upwind terrain and distance to the shoreline are needed (UK NA).")
            return out
        # Most onerous over the directions considered: smallest shore distance, and the town
        # reduction only when every sector considered is town.
        shore = min(float(s) for s in shores)
        town = all(t == "town" for t in types)
        town_km = min(float(t) for t in towns) if (town and towns) else None
        if town and town_km is None:
            if d is not None:
                d.issue("missing", "Distance upwind inside town terrain is needed for the town correction "
                        "(UK NA Figure NA.8).")
            return out
        charts = load_licensed(self.a.licensed_file)
        zeff = max(z - hdis, 1.0)
        if d is not None:
            d.add("x_shore", "Distance upwind to shoreline (smallest)", round(shore, 2), "km", "",
                  "UK NA Figure NA.7", self._get(site, "shore_km").source)
            d.add("z - h_dis", "Effective height", round(zeff, 3), "m", "", "UK NA.2.17")
        if not charts or "ce" not in charts:
            if d is not None:
                d.issue("missing", "UK exposure factor c_e(z) needs Figure NA.7 (and NA.8 for town) "
                        "from your licensed NA, saved as data/licensed/%s. See docs/DATA_SOURCES.md."
                        % self.a.licensed_file, "UK NA Figures NA.7, NA.8")
            return out
        ce = chart_lookup(charts["ce"], zeff, shore)
        cet = 1.0
        if town and town_km is not None:
            if "ceT" not in charts:
                if d is not None:
                    d.issue("missing", "Town correction c_e,T (Figure NA.8) is not in the licensed data file.")
                return out
            cet = chart_lookup(charts["ceT"], zeff, town_km)
        qp = ce * cet * qb
        out["qp"] = qp
        if d is not None:
            d.add("c_e(z)", "Exposure factor", round(ce, 4), "-", "", "UK NA Figure NA.7", "stated",
                  charts.get("source", "user digitised chart"))
            if town:
                d.add("c_e,T(z)", "Town correction", round(cet, 4), "-", "", "UK NA Figure NA.8", "stated")
            d.add("q_p(z)", "Peak velocity pressure", round(qp, 1), "N/m2", "c_e c_e,T q_b",
                  "UK NA Expression (NA.3)")
        return out

    # ------------------------------------------------------------------ profile

    def profile(self, site: Dict[str, Value], heights: Sequence[float],
                wind_from_deg: Optional[float] = None) -> ProfileResult:
        d = Derivation()
        hs = [float(h) for h in heights]
        top = max(hs) if hs else 10.0
        self.point(site, top, wind_from_deg, d)  # the derivation at the top height
        rows = [self.point(site, z, wind_from_deg) for z in hs]
        return ProfileResult(hs, [r["vm"] for r in rows], [r["iv"] for r in rows],
                             [r["qp"] for r in rows], d, wind_from_deg)

    # ------------------------------------------------------------------ zones

    def _wall_cpe(self, h_d: float) -> Dict[str, tuple]:
        xs = [row[0] for row in self.a.walls]
        out = {}
        for zone in ("A", "B", "C", "D", "E"):
            c10 = interp(h_d, xs, [row[1][zone][0] for row in self.a.walls])
            c1 = interp(h_d, xs, [row[1][zone][1] for row in self.a.walls])
            out[zone] = (round(c10, 4), round(c1, 4))
        return out

    def _roof_cpe(self, hp_h: float) -> Dict[str, List[tuple]]:
        xs = [row[0] for row in self.a.roof]
        out: Dict[str, List[tuple]] = {}
        for zone in ("F", "G", "H", "I"):
            pairs = []
            for k in range(len(self.a.roof[0][1][zone])):
                c10 = interp(hp_h, xs, [row[1][zone][k][0] for row in self.a.roof])
                c1 = interp(hp_h, xs, [row[1][zone][k][1] for row in self.a.roof])
                pairs.append((round(c10, 4), round(c1, 4)))
            out[zone] = pairs
        return out

    def block_zones(self, block: Block, site: Dict[str, Value], options: ZoneOptions,
                    north_deg: float = 90.0) -> List[DirectionResult]:
        h = block.height_m
        hp = block.parapet_m
        area = max(options.element_area_m2, 1e-6)
        cpis = [float(c) for c in options.cpi]
        results = []
        for k in range(4):
            d = Derivation()
            nx, ny = block.normal(k)
            wind_from = bearing(nx, ny, north_deg)
            b, dd = block.length(k), block.length(k + 1)
            e = min(b, 2 * h)
            d.add("b", "Crosswind dimension", round(b, 3), "m", "", "%s Figure 7.5" % REF, "derived")
            d.add("d", "Alongwind dimension", round(dd, 3), "m", "", "%s Figure 7.5" % REF, "derived")
            d.add("h", "Height", round(h, 3), "m", "", "", "derived")
            d.add("e", "Zone scale", round(e, 3), "m", "min(b, 2h)", "%s 7.2.2(2)" % REF)
            self.point(site, block.base_m + h, wind_from, d)
            if block.base_m > 0.01:
                d.issue("check", "%s starts %.1f m above ground. Zone rules assume a block standing on "
                        "the ground; heights for q_p are taken from the ground." % (block.mass_id, block.base_m))
            q_cache: Dict[float, Optional[float]] = {}

            def q_at(ze: float, cache=q_cache, wf=wind_from) -> Optional[float]:
                key = round(ze, 4)
                if key not in cache:
                    cache[key] = self.point(site, block.base_m + ze, wf)["qp"]
                return cache[key]

            # Internal pressure uses its own reference height: the largest external reference height of
            # the faces with openings (7.2.9(7)). Openings are not known, so the largest of all is used.
            zi = h + hp
            d.add("z_i", "Reference height for internal pressure", round(zi, 3), "m",
                  "largest z_e (openings not known)", "%s 7.2.9(7)" % REF)
            if block.base_m + zi > ZMAX:
                d.issue("outside_scope", "Reference height %.1f m (roof with parapet, above ground) is above "
                        "200 m, the limit of EN 1991-1-4 (1.1(2), Table 4.1)." % (block.base_m + zi), REF)
            qi = q_at(zi)

            def make(surface, zone, u0, u1, v0, v1, ze, pairs, label="", zi=zi, qi=qi):
                c10 = [p[0] for p in pairs]
                c1 = [p[1] for p in pairs]
                cpe = [round(area_cpe(p[1], p[0], area), 4) for p in pairs]
                q = q_at(ze)
                ok = q is not None and qi is not None
                w = [q * c - qi * ci for c in cpe for ci in cpis] if ok else []
                return Zone(surface, zone, round(u0, 4), round(u1, 4), round(v0, 4), round(v1, 4),
                            round(ze, 3), None if q is None else round(q, 1), c10, c1, cpe, cpis,
                            round(max(w), 1) if w else None, round(min(w), 1) if w else None, label,
                            round(zi, 3), None if qi is None else round(qi, 1))

            zones: List[Zone] = []
            h_d = h / dd
            if h_d > 5:
                d.issue("check", "h/d = %.2f is above 5. Table 7.1 values for h/d = 5 are used for the zones; "
                        "overall loading needs 7.6 to 7.8 and 7.9.2 (Table 7.1 NOTE 2)." % h_d, "%s Table 7.1" % REF)
            wall = self._wall_cpe(h_d)
            d.add("h/d", "Aspect ratio for Table 7.1", round(h_d, 3), "-", "", "%s Table 7.1" % REF)
            if not self.a.cpe_tables_checked:
                d.issue("check", "Pressure coefficients are EN recommended values; check them against the "
                        "%s annex tables." % self.a.code)

            # Windward wall D: reference height strips (Figure 7.4)
            fw = "F%d" % (k + 1)
            for v0, v1, ze in self._strips(h, b, options.strip_height_m):
                zones.append(make(fw, "D", 0, b, v0, v1, ze, [wall["D"]], "D ze=%.1f" % ze))
            # Leeward wall E, ze = h (7.2.2(1) NOTE 1 recommended)
            zones.append(make("F%d" % ((k + 2) % 4 + 1), "E", 0, b, 0, h, h, [wall["E"]]))
            # Side walls A, B, C measured from the windward edge (Figure 7.5)
            if e < dd:
                bands = [("A", 0, e / 5), ("B", e / 5, e), ("C", e, dd)]
            elif e < 5 * dd:
                bands = [("A", 0, e / 5), ("B", e / 5, dd)]
            else:
                bands = [("A", 0, dd)]
            for side, windward_at_start in (((k + 1) % 4, True), ((k + 3) % 4, False)):
                L = block.length(side)
                for zone, s0, s1 in bands:
                    s1 = min(s1, L)
                    u0, u1 = (s0, s1) if windward_at_start else (L - s1, L - s0)
                    zones.append(make("F%d" % (side + 1), zone, u0, u1, 0, h, h, [wall[zone]]))
            # Flat roof F, G, H, I (Figure 7.6, Table 7.2)
            hp_h = hp / h if h > 0 else 0.0
            if hp_h > 0.1:
                d.issue("check", "Parapet ratio hp/h = %.3f is above 0.1; Table 7.2 values for 0.1 are used." % hp_h)
            roof = self._roof_cpe(hp_h)
            ze_roof = h + hp
            if hp > 0:
                d.issue("check", "Roof reference height taken as h + hp = %.2f m (Figure 7.6). Parapet walls "
                        "themselves need 7.4 (free-standing walls), not covered here." % ze_roof)
            s_breaks = [("FG", 0, e / 10), ("H", e / 10, e / 2), ("I", e / 2, dd)]
            for zone, s0, s1 in s_breaks:
                s1 = min(s1, dd)
                if s1 <= s0 + 1e-9:
                    continue
                if zone == "FG":
                    parts = [("F", 0, e / 4), ("G", e / 4, b - e / 4), ("F", b - e / 4, b)]
                    for zz, c0, c1 in parts:
                        if c1 > c0 + 1e-9:
                            u0, u1, v0, v1 = self._roof_rect(block, k, c0, c1, s0, s1)
                            zones.append(make("R", zz, u0, u1, v0, v1, ze_roof, roof[zz]))
                else:
                    u0, u1, v0, v1 = self._roof_rect(block, k, 0, b, s0, s1)
                    zones.append(make("R", zone, u0, u1, v0, v1, ze_roof, roof[zone]))
            d.add("A_loaded", "Element loaded area", round(area, 3), "m2", "", "%s Figure 7.2" % REF, "stated")
            d.add("c_pi", "Internal pressure coefficients", None, "-", " and ".join("%+.2f" % c for c in cpis),
                  "%s 7.2.9(6) NOTE 2" % REF, "assumed")
            results.append(DirectionResult(k, round(wind_from, 2), "F%d" % (k + 1), round(b, 3),
                                           round(dd, 3), zones, d))
        return results

    @staticmethod
    def _strips(h: float, b: float, strip: Optional[float]):
        """Windward wall reference heights, Figure 7.4. Returns (v0, v1, ze)."""
        if h <= b:
            return [(0.0, h, h)]
        if h <= 2 * b:
            return [(0.0, b, b), (b, h, h)]
        out = [(0.0, b, b)]
        mid = h - 2 * b
        step = strip if strip and strip > 0 else b
        n = max(1, int(math.ceil(mid / step - 1e-9)))
        for i in range(n):
            v0 = b + mid * i / n
            v1 = b + mid * (i + 1) / n
            out.append((v0, v1, v1))
        out.append((h - b, h, h))
        return out

    @staticmethod
    def _roof_rect(block: Block, k: int, c0: float, c1: float, s0: float, s1: float):
        """A rectangle in the direction-k frame (crosswind c from corner k, downwind s inward)
        as a rectangle in the common roof frame (u along face F1 from corner 0, v inward)."""
        px, py = block.corners[k]
        dx, dy = block.direction(k)
        nx, ny = block.normal(k)
        ox, oy = block.corners[0]
        ux, uy = block.direction(0)
        vx, vy = -block.normal(0)[0], -block.normal(0)[1]
        us, vs = [], []
        for c in (c0, c1):
            for s in (s0, s1):
                x = px + c * dx - s * nx
                y = py + c * dy - s * ny
                us.append((x - ox) * ux + (y - oy) * uy)
                vs.append((x - ox) * vx + (y - oy) * vy)
        return min(us), max(us), min(vs), max(vs)
