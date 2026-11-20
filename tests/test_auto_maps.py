"""Automatic map layers: the French AREP file and the German DIBt list, read from small stand-ins."""

import pytest
from shapely.geometry import box

from windcalc.site import auto_maps as am
from windcalc.site import maps


def square(x, y, value):
    return {"type": "Feature", "properties": {"V_B0": value},
            "geometry": {"type": "Polygon", "coordinates": [[[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1], [x, y]]]}}


def test_france_joins_cantons_by_vb0():
    doc = {"type": "FeatureCollection", "features": [square(0, 45, 24), square(1, 45, 24), square(0, 46, 26)]}
    layer = maps.parse(am.france_layer(doc))
    assert layer.describe()["values"] == [24.0, 26.0] and layer.describe()["features"] == 2
    v, issues, _ = layer.lookup(45.5, 1.5)
    assert v.value == 24 and v.source == "inferred" and "Licence Ouverte" in v.note


# A cut-down DIBt list: a numbered entry per Kreis group, continuation rows for exceptions, a heading
# entry over sub-entries, a Land-wide entry, a "rest" entry and Mecklenburg-style inherited zones.
SHEETS = {
    "Erläuterung": [(None, "Erläuterung")],
    "NI(03)": [
        (None, "3 Niedersachsen", None, None),
        ("3.1", "Landkreise Aurich und Cuxhaven", "Windzone 4", "alle Gemeinden"),
        ("3.2", "Landkreis Stade", "Windzone 3", "alle Gemeinden, soweit nicht in Windzone 4"),
        (None, None, "Windzone 4", "das Gebiet Kehdingen"),
        ("3.6", "Region Hannover (einschließlich Landeshauptstadt Hannover)", "Windzone 2", "alle Gemeinden"),
    ],
    "BY(09)": [
        ("9.1", "Unterfranken", "Windzone 1", "alle Gemeinden"),
        ("9.7", "Oberbayern", None, None),
        ("9.7.2", "Kreise München, Landeshauptstadt München", "Windzone 2", "alle Gemeinden"),
    ],
    "BB(12)": [("12.1", "Brandenburg", "Windzone 2", "alle Gemeinden")],
    "MV(13)": [
        ("13.1", "Ludwigslust-Parchim", "Windzone 2", "alle Gemeinden"),
        ("13.5", "Nordwestmecklenburg", "Windzone 3", "alle Gemeinden, soweit nicht Windzone 2"),
        ("13.6", "Vorpommern-Rügen", None, "alle Gemeinden, soweit nicht in Windzone 4"),
        ("13.8", "Rostock", None, None),
    ],
}
KREISE = [am.Area(a, n, box(i, 50, i + 1, 51)) for i, (a, n) in enumerate([
    ("03452", "Aurich"), ("03352", "Cuxhaven"), ("03359", "Stade"), ("03241", "Region Hannover"),
    ("03459", "Osnabrück"),
    ("09679", "Würzburg"), ("09162", "München"), ("09184", "München"), ("09175", "Ebersberg"),
    ("12051", "Brandenburg an der Havel"), ("12054", "Potsdam"),
    ("13076", "Ludwigslust-Parchim"), ("13074", "Nordwestmecklenburg"), ("13073", "Vorpommern-Rügen"),
    ("13003", "Rostock"),
])]
RBZ = [am.Area("096", "Unterfranken"), am.Area("091", "Oberbayern")]


def test_dibt_zones_per_kreis():
    z = {a: r["zones"] for a, r in am.dibt_kreis_zones(SHEETS, KREISE, RBZ).items()}
    assert z["03452"] == [4] and z["03352"] == [4]
    assert z["03359"] == [3, 4]  # Stade: zone 3 except Kehdingen in zone 4
    assert z["03241"] == [2]  # "Region Hannover (einschließlich ...)" found by name
    assert z["09679"] == [1]  # Unterfranken is a Regierungsbezirk
    assert z["09162"] == [2] and z["09184"] == [2]
    assert z["12051"] == [2] and z["12054"] == [2]  # "Brandenburg" means the Land, not the city
    assert z["13073"] == [3, 4] and z["13003"] == [3]  # inherited zone 3, exception 4 only for Vorpommern-Rügen


def test_unnamed_kreis_takes_the_land_maximum_with_a_check():
    rows = am.dibt_kreis_zones(SHEETS, KREISE, RBZ)
    assert rows["03459"] == {"zones": [2, 3, 4], "named": False, "sheet": "NI(03)", "unplaced": []}
    assert rows["09175"]["zones"] == [1, 2] and not rows["09175"]["named"]
    layer = maps.parse(am.germany_layer(SHEETS, KREISE, RBZ))
    v, issues, _ = layer.lookup(50.5, 4.5)  # Osnabrück, the fifth square
    assert v.value == 30.0 and any("not named in the DIBt list" in i.message for i in issues)
    v, issues, _ = layer.lookup(50.5, 2.5)  # Stade
    assert v.value == 30.0 and any("zones 3 and 4" in i.message for i in issues)
    v, issues, _ = layer.lookup(50.5, 3.5)  # Hannover
    assert v.value == 25.0 and not [i for i in issues if "DIBt" in i.message]


def test_auto_maps_are_off_in_tests():
    assert am.ensure() == {}


@pytest.mark.parametrize("token,expected", [("Kreis Wartburg", "Wartburgkreis"),
                                            ("Bitburg-Prüm", "Eifelkreis Bitburg-Prüm"),
                                            ("kreisfreie Stadt Kempten", "Kempten (Allgäu)")])
def test_name_matching(token, expected):
    areas = [am.Area("1", "Wartburgkreis"), am.Area("2", "Eifelkreis Bitburg-Prüm"), am.Area("3", "Kempten (Allgäu)"),
             am.Area("4", "Gotha")]
    assert [a.name for a in am._match(token, areas)] == [expected]


def test_unmatched_entry_still_counts_for_the_land_maximum():
    # Codex review case: an unmatched name in zone 4 must not vanish from the Land's fallback.
    sheets = {"NI(03)": [("3.1", "Landkreis Nirgendwo", "Windzone 4", "alle Gemeinden"),
                         ("3.2", "Landkreis Harburg", "Windzone 2", "alle Gemeinden")]}
    kreise = [am.Area("03353", "Harburg", box(0, 50, 1, 51)), am.Area("03452", "Aurich", box(1, 50, 2, 51))]
    rows = am.dibt_kreis_zones(sheets, kreise, [])
    assert rows["03452"]["zones"] == [2, 4] and not rows["03452"]["named"]  # fallback keeps zone 4
    assert rows["03353"]["zones"] == [2] and rows["03353"]["unplaced"] == [("Landkreis Nirgendwo", 4)]
    layer = maps.parse(am.germany_layer(sheets, kreise, []))
    v, issues, _ = layer.lookup(50.5, 0.5)  # Harburg
    assert v.value == 25.0 and any("Nirgendwo" in i.message for i in issues)
    assert layer.lookup(50.5, 1.5)[0].value == 30.0  # Aurich: the Land maximum
