from fastapi.testclient import TestClient

from windcalc.api.app import app
from windcalc.massing import rectangle

client = TestClient(app)

SITE = {"vb0": {"value": 25, "unit": "m/s", "source": "stated"},
        "terrain_category": {"value": "III", "source": "stated"}}
MASS = {"id": "M1", "footprint": [rectangle(0, 0, 30, 12)], "floors": 15, "height_m": 45}


def test_root_points_to_the_app():
    r = client.get("/")
    assert r.status_code == 200 and "127.0.0.1:5180" in r.text


def test_codes_lists_forms_and_planned():
    r = client.get("/api/codes").json()
    keys = [c["key"] for c in r["available"]]
    assert "EN1991-1-4/CEN" in keys and "EN1991-1-4/UK" in keys
    cen = next(c for c in r["available"] if c["key"] == "EN1991-1-4/CEN")
    assert any(p["key"] == "vb0" for p in cen["parameters"])
    assert any(p["key"] == "IS875-3/IN" for p in r["planned"])


def test_profile_shape():
    r = client.post("/api/profile", json={"values": SITE, "height_m": 40, "points": 5}).json()
    assert r["heights"] == [0, 10, 20, 30, 40]
    assert all(q > 0 for q in r["qp"]) and r["qp"] == sorted(r["qp"])
    assert any(s["symbol"] == "q_p(z)" for s in r["steps"])


def test_study_and_panels():
    body = {"values": SITE, "masses": [MASS], "element_area_m2": 4.5}
    s = client.post("/api/study", json=body).json()
    assert s["schema"] == "windcalc.study/0.1" and s["blocks"][0]["in_scope"]
    p = client.post("/api/panels", json={**body, "panels": [
        {"id": "corner", "mass_id": "M1", "surface": "F1", "u0": 0, "u1": 1.5, "v0": 42, "v1": 45},
        {"id": "middle", "mass_id": "M1", "surface": "F1", "u0": 14, "u1": 15.5, "v0": 0, "v1": 3}]}).json()
    corner, middle = p["panels"]
    assert corner["w_min"] < middle["w_min"] < 0 < middle["w_max"]


def test_unknown_code_is_404():
    assert client.post("/api/profile", json={"code": "XX/YY", "values": {}}).status_code == 404


def test_land_cover_failure_is_not_read_as_sea(monkeypatch):
    # Codex review case: a server error for a land tile must not become class 0 (water).
    import pytest
    import rasterio

    from windcalc.site import infer

    def broken(*a, **k):
        raise rasterio.errors.RasterioIOError("HTTP response code: 503")

    monkeypatch.setattr(rasterio, "open", broken)
    monkeypatch.setattr(infer, "_tile_status", lambda url: 503)
    with pytest.raises(rasterio.errors.RasterioIOError):
        infer.sample_landcover([(51.5, -0.12)])
    monkeypatch.setattr(infer, "_tile_status", lambda url: 404)
    assert list(infer.sample_landcover([(0.0, -30.0)])) == [0]
