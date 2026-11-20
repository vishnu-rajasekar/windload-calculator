"""Map layers: zones, contour interpolation, coverage, checks, files and the API.

Distances are geodesic (local azimuthal equidistant projection): 0.025 deg of latitude near 50 N is 2.78 km.
"""

import pytest
from fastapi.testclient import TestClient

from windcalc.site import maps as hazardmaps
from windcalc.site.maps import LayerError, lookup_site, parse


@pytest.fixture(autouse=True)
def data_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("WINDCALC_LICENSED_DIR", str(tmp_path / "licensed"))
    monkeypatch.setenv("WINDCALC_MAPS_DIR", str(tmp_path / "maps"))
    return tmp_path


def meta(**kw):
    m = {"schema": hazardmaps.SCHEMA, "id": "test-map", "title": "Test map", "hazard": "wind", "kind": "contours",
         "codes": ["EN1991-1-4/UK"], "parameter": "vb_map", "unit": "m/s", "source": "made up for tests"}
    m.update(kw)
    return m


def line(lat, value, lon0=-1.0, lon1=1.0):
    return {"type": "Feature", "properties": {"value": value},
            "geometry": {"type": "LineString", "coordinates": [[lon0, lat], [lon1, lat]]}}


def box(lon0, lat0, lon1, lat1, value=None, label="", holes=(), role=None):
    ring = [[lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0]]
    props = {"value": value, "label": label}
    if role:
        props = {"role": role}
    return {"type": "Feature", "properties": props,
            "geometry": {"type": "Polygon", "coordinates": [ring] + [list(h) for h in holes]}}


def contours(**kw):
    return {"type": "FeatureCollection", "windcalc": meta(**kw), "features": [line(50.0, 22), line(50.1, 24)]}


def zones(**kw):
    hole = [[0.2, 50.2], [0.4, 50.2], [0.4, 50.4], [0.2, 50.4], [0.2, 50.2]]
    return {"type": "FeatureCollection", "windcalc": meta(kind="zones", **kw), "features": [
        box(0, 50, 1, 51, 22.5, "1", holes=[hole]), box(1, 50, 2, 51, 25.0, "2"), box(0.2, 50.2, 0.4, 50.4, 27.5, "3")]}


# ------------------------------------------------------------------ contours


def test_contour_interpolation_by_hand():
    # 50.025 N: 2.764 km to the 22 line, 8.293 km to the 24 line. 22 + 2 x 2.764 / 11.057 = 22.5.
    v, issues, detail = parse(contours()).lookup(50.025, 0.0)
    assert v.source == "inferred" and v.value == pytest.approx(22.5, abs=1e-3) and v.unit == "m/s"
    assert not issues and "22 and 24" in detail["how"] and "made up for tests" in v.note


def test_contour_upper_rule_takes_the_higher_line():
    v, _, _ = parse(contours(rule="upper")).lookup(50.025, 0.0)
    assert v.value == 24


def test_beyond_the_last_contour_uses_its_value_and_asks_for_a_check():
    v, issues, _ = parse(contours()).lookup(49.95, 0.0)
    assert v.value == 22 and issues[0].level == "check" and "beyond the 22" in issues[0].message


def test_far_from_every_contour_is_missing_not_guessed():
    v, _, _ = parse(contours()).lookup(52.0, 0.0)
    assert v.missing and "off the map" in v.note


def test_coverage_area_limits_the_map():
    doc = contours()
    doc["features"].append(box(-1, 49.9, 1, 50.2, role="coverage"))
    layer = parse(doc)
    assert layer.lookup(50.05, 2.0)[0].missing
    assert layer.lookup(50.05, 0.5)[0].value == pytest.approx(23.0, abs=1e-3)


# ------------------------------------------------------------------ zones


def test_zone_value_holes_and_outside():
    layer = parse(zones())
    v, issues, detail = layer.lookup(50.5, 0.5)
    assert v.value == 22.5 and not issues and detail["how"] == "zone 1"
    assert layer.lookup(50.5, 1.5)[0].value == 25.0
    assert layer.lookup(50.3, 0.3)[0].value == 27.5  # in the hole of zone 1, inside zone 3
    assert layer.lookup(50.5, 3.0)[0].missing


def test_near_a_higher_zone_asks_for_a_check():
    # 0.005 deg of longitude at 50.5 N is about 0.35 km from zone 2.
    v, issues, _ = parse(zones()).lookup(50.5, 0.995)
    assert v.value == 22.5 and issues and "from a zone with vb_map = 25" in issues[0].message
    # Next to a lower zone there is nothing to check.
    assert not parse(zones()).lookup(50.5, 1.005)[1]


# ------------------------------------------------------------------ checking a layer


def test_layer_problems_are_listed():
    bad = contours(source="")
    bad["features"].append({"type": "Feature", "properties": {"value": "abc"},
                            "geometry": {"type": "LineString", "coordinates": [[0, 50], [1, 50]]}})
    with pytest.raises(LayerError) as err:
        parse(bad)
    assert any("source is required" in e for e in err.value.errors)
    good_meta_bad_data = contours()
    good_meta_bad_data["features"] = [line(50, "abc"), box(0, 50, 1, 51, 22)]
    with pytest.raises(LayerError) as err:
        parse(good_meta_bad_data)
    assert any("must be a number" in e for e in err.value.errors)
    assert any("needs LineString" in e for e in err.value.errors)


def test_projected_coordinates_are_refused():
    doc = contours()
    doc["features"] = [{"type": "Feature", "properties": {"value": 22},
                        "geometry": {"type": "LineString", "coordinates": [[530000, 180000], [531000, 180000]]}}]
    with pytest.raises(LayerError) as err:
        parse(doc)
    assert "EPSG:4326" in err.value.errors[0]


def test_value_field_and_number_text():
    doc = contours(value_field="VB")
    doc["features"] = [{"type": "Feature", "properties": {"VB": "22"}, "geometry": line(50.0, 0)["geometry"]},
                       {"type": "Feature", "properties": {"VB": 24}, "geometry": line(50.1, 0)["geometry"]}]
    assert parse(doc).lookup(50.025, 0)[0].value == pytest.approx(22.5, abs=1e-3)


# ------------------------------------------------------------------ site lookup by code


def test_lookup_site_fills_only_the_codes_a_layer_serves():
    layers = [parse(contours())]
    uk = lookup_site("EN1991-1-4/UK", 50.025, 0.0, layers)
    assert uk["values"]["vb_map"]["source"] == "inferred" and uk["values"]["vb_map"]["value"] == pytest.approx(22.5)
    assert lookup_site("EN1991-1-4/CEN", 50.025, 0.0, layers)["values"] == {}


def test_layers_that_disagree_use_the_highest_and_say_so():
    layers = [parse(contours()), parse(contours(id="other", title="Other", rule="upper"))]
    r = lookup_site("EN1991-1-4/UK", 50.025, 0.0, layers)
    assert r["values"]["vb_map"]["value"] == 24
    assert any("disagree" in i["message"] for i in r["issues"])


def test_outside_every_layer_stays_missing():
    r = lookup_site("EN1991-1-4/UK", 52.0, 0.0, [parse(contours())])
    assert r["values"]["vb_map"]["source"] == "missing"
    assert any("No map layer" in i["message"] for i in r["issues"])


# ------------------------------------------------------------------ files


def test_save_load_replace_delete(data_dirs):
    layer = hazardmaps.save_layer(contours())
    assert layer.folder == "licensed" and (data_dirs / "licensed" / "maps" / "test-map.geojson").exists()
    assert [x.id for x in hazardmaps.load_layers()[0]] == ["test-map"]
    with pytest.raises(LayerError):
        hazardmaps.save_layer(contours())
    hazardmaps.save_layer(contours(title="Renamed"), replace=True)
    assert hazardmaps.find_layer("test-map").meta["title"] == "Renamed"
    with pytest.raises(LayerError):
        hazardmaps.save_layer(contours(), folder="open", replace=True)
    assert hazardmaps.delete_layer("test-map") and not hazardmaps.load_layers()[0]


def test_unreadable_files_are_reported(data_dirs):
    d = data_dirs / "maps"
    d.mkdir()
    (d / "broken.geojson").write_text("{not json")
    layers, problems = hazardmaps.load_layers()
    assert not layers and problems[0]["file"] == "data/maps/broken.geojson"


# ------------------------------------------------------------------ API


def test_api_import_list_lookup_delete():
    from windcalc.api.app import app

    client = TestClient(app)
    qgis = {"type": "FeatureCollection", "features": [line(50.0, 22), line(50.1, 24)]}
    body = {"layer": qgis, "meta": {k: v for k, v in meta().items() if k != "schema"}}
    r = client.post("/api/maps/import", json=body)
    assert r.status_code == 200 and r.json()["folder"] == "licensed" and r.json()["values"] == [22, 24]
    listed = client.get("/api/maps").json()
    assert [x["id"] for x in listed["layers"]] == ["test-map"]
    assert client.get("/api/maps/test-map").json()["windcalc"]["schema"] == hazardmaps.SCHEMA
    hit = client.post("/api/maps/lookup", json={"lat": 50.025, "lon": 0.0, "code": "EN1991-1-4/UK"}).json()
    assert hit["values"]["vb_map"]["value"] == pytest.approx(22.5)
    wrong = {**body, "meta": {**body["meta"], "id": "x", "codes": ["EN1991-1-4/CEN"]}}
    r = client.post("/api/maps/import", json=wrong)
    assert r.status_code == 422 and "no number input 'vb_map'" in r.json()["detail"]
    assert client.delete("/api/maps/test-map").status_code == 200
    assert client.get("/api/maps/test-map").status_code == 404


def test_beyond_the_last_contour_at_a_line_end():
    # Codex review case: the path to the far line touches the near line's end, not its middle.
    doc = contours()
    doc["features"] = [line(50.0, 24), line(50.1, 22)]
    v, issues, _ = parse(doc).lookup(49.95, 1.0)
    assert v.value == 24 and issues and "beyond the 24" in issues[0].message


def test_past_the_end_of_the_lines_takes_the_higher_value():
    v, issues, detail = parse(contours()).lookup(50.05, 1.5)  # east of where both lines stop
    assert v.value == 24 and "past the end" in detail["how"] and issues[0].level == "check"
