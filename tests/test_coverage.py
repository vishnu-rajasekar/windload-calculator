"""Coverage: what the tool can do in each country, built from the code registry and map layers."""

import pytest
from fastapi.testclient import TestClient

from windcalc import coverage
from windcalc.site import maps as hazardmaps


@pytest.fixture(autouse=True)
def data_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("WINDCALC_LICENSED_DIR", str(tmp_path / "licensed"))
    monkeypatch.setenv("WINDCALC_MAPS_DIR", str(tmp_path / "maps"))


def layer(codes, **meta):
    m = {"schema": hazardmaps.SCHEMA, "id": "m-" + "-".join(c.split("/")[1].lower() for c in codes), "title": "T",
         "hazard": "wind", "kind": "contours", "codes": codes, "parameter": "vb0", "unit": "m/s", "source": "test"}
    m.update(meta)
    feats = [{"type": "Feature", "properties": {"value": v},
              "geometry": {"type": "LineString", "coordinates": [[2.0, lat], [3.0, lat]]}}
             for lat, v in ((47, 24), (48, 26))]
    return hazardmaps.parse({"type": "FeatureCollection", "windcalc": m, "features": feats})


def test_wind_code_status_by_country():
    w = coverage.wind_codes()
    assert w["GB"]["status"] == "annex_partial" and w["GB"]["code"] == "EN1991-1-4/UK"
    assert w["FR"]["status"] == "recommended" and w["FR"]["code"] == "EN1991-1-4/CEN" and not w["FR"]["planned"]
    assert w["DE"]["status"] == "recommended" and w["DE"]["planned"] == "EN1991-1-4/DE"
    assert w["IN"]["status"] == "planned" and w["IN"]["code"] is None
    assert "BR" not in w


def test_country_of_code_keys():
    assert coverage.country_of("EN1991-1-4/UK") == "GB"
    assert coverage.country_of("IS875-3/IN") == "IN"
    assert coverage.country_of("EN1991-1-4/CEN") is None


def test_layer_countries_explicit_then_codes_then_geometry():
    assert coverage.layer_countries(layer(["EN1991-1-4/UK"], countries=["ie"])) == ["IE"]
    assert coverage.layer_countries(layer(["EN1991-1-4/UK"])) == ["GB"]
    cen = layer(["EN1991-1-4/CEN"])
    assert coverage.layer_countries(cen) == []
    seen = []
    assert coverage.layer_countries(cen, lambda pts: seen.extend(pts) or ["FR"]) == ["FR"]
    assert seen and all(2.0 <= lon <= 3.0 for lon, _ in seen)


def test_build_marks_layers_and_hand_typed_countries():
    cen = layer(["EN1991-1-4/CEN"])
    r = coverage.build([cen], {cen.id: ["FR"]})
    c = r["countries"]
    assert c["FR"]["maps"] == "layer" and c["FR"]["wind_layers"][0]["id"] == cen.id
    assert c["DE"]["maps"] == "no_layer"  # code ready, value typed by hand
    assert c["IN"]["maps"] == "none" and c["IN"]["seismic"] == "planned"
    assert c["GB"]["wind"] == "annex_partial" and c["DE"]["wind_planned"]
    assert "BR" not in c
    assert r["counts"]["wind"]["annex_partial"] == 1 and r["counts"]["maps"]["layer"] == 1


def test_bad_countries_list_is_refused():
    with pytest.raises(hazardmaps.LayerError):
        layer(["EN1991-1-4/UK"], countries=["GBR"])


def test_coverage_api():
    from windcalc.api.app import app

    r = TestClient(app).get("/api/coverage").json()
    assert [t["key"] for t in r["topics"]] == ["wind", "maps", "site", "seismic"]
    assert r["countries"]["GB"]["wind"] == "annex_partial" and r["countries"]["US"]["wind"] == "planned"
