"""EN 1991-1-4 checks against hand calculations and the standard's own figures."""

import math

import pytest

from windcalc.codes import get_code
from windcalc.codes.base import ZoneOptions, sectors_near
from windcalc.massing import Edit, Mass, box_mass, rectangle, rectangular_block, replay
from windcalc.study import panel_pressure, run_study
from windcalc.values import Value

CEN = "EN1991-1-4/CEN"


def site(vb0=25.0, cat="II", **kw):
    s = {"vb0": Value(vb0, "m/s", "stated"), "terrain_category": Value(cat, "", "stated")}
    s.update(kw)
    return s


def hand_qp(vb, cat, z, rho=1.25):
    z0, zmin = {"0": (0.003, 1), "I": (0.01, 1), "II": (0.05, 2), "III": (0.3, 5), "IV": (1.0, 10)}[cat]
    kr = 0.19 * (z0 / 0.05) ** 0.07
    zz = max(z, zmin)
    vm = kr * math.log(zz / z0) * vb
    iv = 1 / math.log(zz / z0)
    return (1 + 7 * iv) * 0.5 * rho * vm**2


@pytest.mark.parametrize("cat,z", [("0", 5), ("II", 10), ("III", 3), ("III", 40), ("IV", 120)])
def test_peak_pressure_matches_hand_calc(cat, z):
    code = get_code(CEN)
    p = code.point(site(cat=cat), z)
    assert p["qp"] == pytest.approx(hand_qp(25.0, cat, z), rel=1e-9)


def test_exposure_factor_matches_figure_4_2():
    # EN 1991-1-4 Figure 4.2: ce(10 m) is about 2.35 in category II and about 1.7 in III.
    code = get_code(CEN)
    p2 = code.point(site(cat="II"), 10)
    p3 = code.point(site(cat="III"), 10)
    assert p2["qp"] / p2["qb"] == pytest.approx(2.35, abs=0.02)
    assert p3["qp"] / p3["qb"] == pytest.approx(1.71, abs=0.03)


def test_hand_value_category_ii_10m():
    # vb = 25: kr = 0.19, cr = 0.19 ln(200) = 1.00668, vm = 25.167, Iv = 0.18874,
    # qp = 2.32116 * 0.5 * 1.25 * 25.167^2 = 918.9 N/m2
    p = get_code(CEN).point(site(), 10)
    assert p["qp"] == pytest.approx(918.9, abs=0.2)


def test_missing_wind_speed_is_missing_not_zero():
    code = get_code(CEN)
    from windcalc.values import Derivation

    d = Derivation()
    p = code.point({"terrain_category": Value("II", "", "stated")}, 10, None, d)
    assert p["qp"] is None
    assert any(i.level == "missing" for i in d.issues)


def test_sector_terrain_uses_smoothest_within_45_degrees():
    cats = ["III"] * 12
    cats[6] = "0"  # sea to the south (wind from 180)
    s = site(terrain_category=Value(cats, "", "inferred"))
    code = get_code(CEN)
    south = code.point(s, 10, wind_from=180)
    north = code.point(s, 10, wind_from=0)
    assert south["qp"] == pytest.approx(hand_qp(25, "0", 10))
    assert north["qp"] == pytest.approx(hand_qp(25, "III", 10))
    assert sectors_near(180) == [5, 6, 7]


def test_cprob_for_10_year_return():
    # Expression (4.2) with p = 0.1: ((1 - 0.2 ln(-ln 0.9)) / (1 - 0.2 ln(-ln 0.98)))^0.5 = 0.90248
    code = get_code(CEN)
    p = code.point(site(p_annual=Value(0.1, "-", "stated")), 10)
    assert p["vb"] == pytest.approx(25 * 0.90248, rel=1e-5)


# ------------------------------------------------------------------ zones


def block_20x10x15():
    m = box_mass("M1", 0, 0, 20, 10, 15)
    b, why = rectangular_block(m)
    assert b is not None, why
    return m, b


def zones_of(dr, surface, zone=None):
    return [z for z in dr.zones if z.surface == surface and (zone is None or z.zone == zone)]


def test_wall_zones_for_wind_on_long_face():
    _, b = block_20x10x15()
    dirs = get_code(CEN).block_zones(b, site(), ZoneOptions(element_area_m2=10.0))
    d0 = dirs[0]
    assert d0.windward == "F1" and d0.wind_from_deg == pytest.approx(180.0)
    assert (d0.b, d0.d) == (20.0, 10.0)
    # e = min(20, 30) = 20 >= d = 10: side walls are A (e/5 = 4 m) and B (the rest)
    side = zones_of(d0, "F2")
    assert [(z.zone, z.u0, z.u1) for z in side] == [("A", 0, 4.0), ("B", 4.0, 10.0)]
    # F4 runs from corner 3 to corner 0, so its windward end is at u = L
    side4 = zones_of(d0, "F4")
    assert [(z.zone, z.u0, z.u1) for z in side4] == [("A", 6.0, 10.0), ("B", 0.0, 6.0)]
    # h/d = 1.5: D = +0.8, E between -0.5 (h/d 1) and -0.7 (h/d 5): -0.525
    (D,) = zones_of(d0, "F1")
    (E,) = zones_of(d0, "F3")
    assert D.zone == "D" and D.cpe10 == [0.8] and D.ze == 15
    assert E.cpe10 == [pytest.approx(-0.525)]


def test_roof_zones_and_area_rule():
    _, b = block_20x10x15()
    dirs = get_code(CEN).block_zones(b, site(), ZoneOptions(element_area_m2=1.0))
    roof = zones_of(dirs[0], "R")
    labels = sorted(z.zone for z in roof)
    assert labels == ["F", "F", "G", "H"]  # e/2 = 10 = d, so no zone I
    F = [z for z in roof if z.zone == "F"][0]
    assert (F.v0, F.v1) == (0.0, 2.0) and F.u1 - F.u0 == pytest.approx(5.0)
    assert F.cpe == [-2.5]  # A <= 1 m2 gives cpe,1
    # 5 m2: cpe = cpe1 - (cpe1 - cpe10) log10(5)
    dirs5 = get_code(CEN).block_zones(b, site(), ZoneOptions(element_area_m2=5.0))
    F5 = [z for z in zones_of(dirs5[0], "R") if z.zone == "F"][0]
    assert F5.cpe[0] == pytest.approx(-2.5 + 0.7 * math.log10(5), abs=1e-4)


def test_net_pressure_uses_both_internal_coefficients():
    _, b = block_20x10x15()
    dirs = get_code(CEN).block_zones(b, site(), ZoneOptions(element_area_m2=10.0, cpi=(0.2, -0.3)))
    (D,) = zones_of(dirs[0], "F1")
    q = hand_qp(25, "II", 15)
    assert D.w_max == pytest.approx(q * (0.8 + 0.3), abs=0.2)
    assert D.w_min == pytest.approx(q * (0.8 - 0.2), abs=0.2)


def test_windward_strips_for_tall_block():
    from windcalc.codes.en1991_1_4.code import EN1991_1_4

    assert EN1991_1_4._strips(10, 20, None) == [(0.0, 10, 10)]
    assert EN1991_1_4._strips(30, 20, None) == [(0.0, 20, 20), (20, 30, 30)]
    strips = EN1991_1_4._strips(100, 20, 15)
    assert strips[0] == (0.0, 20, 20) and strips[-1] == (80, 100, 100)
    assert all(s[2] == s[1] for s in strips)  # ze is the top of each strip
    assert max(s[1] - s[0] for s in strips[1:-1]) <= 15 + 1e-9


def test_rotated_block_gives_same_pressures():
    a = run_study(CEN, site(), [box_mass("M", 0, 0, 20, 10, 15)])
    b = run_study(CEN, site(), [box_mass("M", 5, 5, 20, 10, 15, angle_deg=30)])
    ea = sorted((c["surface"], c["w_min"]) for c in a["blocks"][0]["envelope"])
    eb = sorted((c["surface"], c["w_min"]) for c in b["blocks"][0]["envelope"])
    assert ea == eb
    assert b["blocks"][0]["directions"][0]["wind_from_deg"] == pytest.approx(150.0)


# ------------------------------------------------------------------ study and envelope


def test_envelope_corner_takes_worst_direction():
    s = run_study(CEN, site(), [box_mass("M1", 0, 0, 20, 10, 15)], options=ZoneOptions(element_area_m2=1))
    blk = s["blocks"][0]
    # The corner strip of F1 is zone A when wind hits F2 or F4 (cpe,1 = -1.4)
    q = hand_qp(25, "II", 15)
    corner = panel_pressure(s, "M1", "F1", 0, 1, 0, 3)
    assert corner["w_min"] == pytest.approx(q * (-1.4 - 0.2), abs=0.2)
    assert "zone A" in corner["governs_min"]
    # Middle of F1 is D when wind hits F1, so the positive envelope is D's
    mid = panel_pressure(s, "M1", "F1", 9, 11, 0, 3)
    assert mid["w_max"] == pytest.approx(q * (1.0 + 0.3), abs=0.2)
    # Every cell has a polygon on the face
    assert all(len(c["polygon"]) == 4 for c in blk["envelope"])


def test_non_rectangular_mass_is_outside_scope():
    L = Mass("L1", footprint=[[(0, 0), (20, 0), (20, 10), (10, 10), (10, 20), (0, 20), (0, 0)]],
             floors=5, height_m=15)
    s = run_study(CEN, site(), [L])
    assert s["blocks"][0]["in_scope"] is False
    assert any(i["level"] == "outside_scope" for i in s["issues"])


def test_missing_input_makes_envelope_missing():
    s = run_study(CEN, {"terrain_category": Value("II", "", "stated")}, [box_mass("M", 0, 0, 20, 10, 15)])
    assert all(c["w_max"] is None for c in s["blocks"][0]["envelope"])
    assert panel_pressure(s, "M", "F1", 0, 1, 0, 1)["w_max"] is None


def test_edits_replay_like_multitude():
    base = [Mass("M1", footprint=[rectangle(0, 0, 20, 10)], floors=5, height_m=15)]
    edits = [Edit("e1", "storeys", ["M1"], {"floors": 10}),
             Edit("e2", "rotate", ["M1"], {"angle": 90, "ox": 0, "oy": 0}),
             Edit("e3", "twist", ["M1"], {"angle": 10})]
    out, log = replay(base, edits)
    assert out[0].height_m == 30
    xs = [p[0] for p in out[0].footprint[0]]
    assert min(xs) == pytest.approx(-10)
    assert len(log) == 1 and "twist" in log[0]


def test_parapet_reduces_roof_suction():
    m = box_mass("M", 0, 0, 20, 10, 20)
    plain = run_study(CEN, site(), [m])
    para = run_study(CEN, site(), [m], parapet_m=1.0)  # hp/h = 0.05
    f_plain = min(z["cpe10"][0] for z in plain["blocks"][0]["directions"][0]["zones"] if z["zone"] == "F")
    f_para = min(z["cpe10"][0] for z in para["blocks"][0]["directions"][0]["zones"] if z["zone"] == "F")
    assert (f_plain, f_para) == (-1.8, -1.4)


def test_uk_annex_reports_missing_charts_not_a_number(tmp_path, monkeypatch):
    monkeypatch.setenv("WINDCALC_LICENSED_DIR", str(tmp_path))
    code = get_code("EN1991-1-4/UK")
    s = {"vb_map": Value(21.5, "m/s", "stated"), "altitude_m": Value(13, "m", "inferred"),
         "terrain_uk": Value("town", "", "stated"), "shore_km": Value(60, "km", "inferred"),
         "town_km": Value(5, "km", "inferred")}
    from windcalc.values import Derivation

    d = Derivation()
    p = code.point(s, 10, 240, d)
    assert p["qp"] is None
    # vb = 21.5 * 1.013 * cdir(210..270 -> max 1.00); qb = 0.613 vb^2
    assert p["vb"] == pytest.approx(21.5 * 1.013, rel=1e-6)
    assert p["qb"] == pytest.approx(0.613 * (21.5 * 1.013) ** 2, rel=1e-3)
    assert any("Figure NA.7" in i.message for i in d.issues)


def test_uk_annex_uses_digitised_chart_when_given(tmp_path, monkeypatch):
    import json

    chart = {"source": "test values, not the NA",
             "ce": {"z": [2, 10, 100], "x": [0, 100], "values": [[2.0, 1.6], [3.0, 2.5], [4.0, 3.6]]}}
    (tmp_path / "uk_na_exposure.json").write_text(json.dumps(chart))
    monkeypatch.setenv("WINDCALC_LICENSED_DIR", str(tmp_path))
    code = get_code("EN1991-1-4/UK")
    s = {"vb_map": Value(20, "m/s", "stated"), "altitude_m": Value(0, "m", "stated"),
         "terrain_uk": Value("country", "", "stated"), "shore_km": Value(50, "km", "stated"),
         "cdir": Value(1.0, "-", "stated")}
    p = code.point(s, 10, 0)
    assert p["qp"] == pytest.approx(2.75 * 0.613 * 400, rel=1e-3)


# ------------------------------------------------------------------ Codex review cases (2026-11-20)


def test_internal_pressure_uses_its_own_reference_height():
    # 10 x 20 x 30 m block, category II, vb0 25 m/s, 1 m2. Wind on the 10 m face: strips of 10 m (h > 2b).
    # Lowest windward strip D: w_max = qp(10) x cpe,1 (1.0) - qp(zi = h = 30) x (-0.3)  (7.2.9(7)).
    m = box_mass("M1", 0, 0, 10, 20, 30)
    s = run_study(CEN, site(), [m], options=ZoneOptions(element_area_m2=1.0))
    blk = s["blocks"][0]
    dr = next(d for d in blk["directions"] if d["b"] == pytest.approx(10))
    low = min((z for z in dr["zones"] if z["zone"] == "D"), key=lambda z: z["v0"])
    assert low["ze"] == pytest.approx(10) and low["zi"] == pytest.approx(30)
    expected = hand_qp(25, "II", 10) * 1.0 - hand_qp(25, "II", 30) * -0.3
    assert expected == pytest.approx(1281.5, abs=0.2)  # Codex's hand figure
    assert low["w_max"] == pytest.approx(expected, abs=0.1)


@pytest.mark.parametrize("key", ["co", "cseason", "p_annual"])
def test_cleared_factor_stays_missing(key):
    code = get_code(CEN)
    s = site(**{key: Value(None, "-", "missing")})
    assert code.point(s, 10)["qp"] is None
    prof = code.profile(s, [10])
    assert prof.qp == [None] and any(i.level == "missing" for i in prof.derivation.issues)


def test_cleared_sector_is_missing_not_an_error():
    code = get_code(CEN)
    cdir = [1.0] * 12
    cdir[3] = None
    s = site(cdir=Value(cdir, "-", "stated"))
    assert code.point(s, 10)["qp"] is None  # all sectors are considered when no direction is given
    assert code.point(s, 10, wind_from=270)["qp"] == pytest.approx(hand_qp(25, "II", 10))  # sector 090 not near
    cats = ["II"] * 12
    cats[0] = None
    assert code.point(site(cat=cats), 10)["qp"] is None


def test_typed_zero_seasonal_factor_is_not_replaced_by_one():
    code = get_code(CEN)
    assert code.point(site(cseason=Value(0.0, "-", "stated")), 10)["qp"] == 0.0


def test_over_200_m_is_outside_scope_with_no_numbers():
    tall = run_study(CEN, site(), [box_mass("T", 0, 0, 40, 40, 210)])
    assert tall["blocks"][0]["in_scope"] is False and "200 m" in tall["blocks"][0]["reason"]
    assert panel_pressure(tall, "T", "F1", 0, 1, 0, 1)["w_max"] is None
    # 199 m with a 2 m parapet: the roof reference height is 201 m.
    s = run_study(CEN, site(), [box_mass("P", 0, 0, 40, 40, 199)], parapet_m=2.0)
    assert s["blocks"][0]["in_scope"] is False


def test_panel_must_lie_on_the_face():
    s = run_study(CEN, site(), [box_mass("M1", 0, 0, 10, 20, 30)])
    bad = panel_pressure(s, "M1", "F1", -10, 1, 0, 1)
    assert bad["w_max"] is None and "outside" in bad["reason"]
    assert panel_pressure(s, "M1", "F1", 2, 1, 0, 1)["w_max"] is None  # u0 > u1
    assert panel_pressure(s, "M1", "F1", 0, 1, 0, 1)["w_max"] is not None
