"""Terrain from land cover: the Annex A.2 smoother-area rule, checked by hand (no downloads)."""

import math

import numpy as np
import pytest

from windcalc.site import infer


def sector_spots(sector=0):
    """Sample spots of one sector, as infer_site makes them: (bearing, distance, area, spacing)."""
    out = []
    for r0, r1 in infer.RINGS:
        step = 20.0 if r1 <= 500 else 40.0
        out += [(b, r, a, step) for b, r, a in infer.wedge_samples(sector, r0, r1, step)]
    return [np.array(x) for x in zip(*out)]


def test_spot_areas_add_up_by_hand():
    b, r, a, st = sector_spots()
    # Each ring of spots at radius r stands for spacing x (30 degrees in radians) x r.
    ring0 = 20 * sum(range(35, 245, 20))     # 35 ... 235 m
    ring1 = 20 * sum(range(260, 500, 20))    # 260 ... 480 m
    ring2 = 40 * sum(range(520, 1000, 40))   # 520 ... 960 m
    assert a[r < 1000].sum() == pytest.approx(math.pi / 6 * (ring0 + ring1 + ring2))


def test_one_smoother_area_within_1km_governs():
    # Codex review case: built-up land (III) with one band of cropland (II). Averaging gives III;
    # Annex A.2 says only areas under 10% may be ignored, so the band makes the sector II.
    b, r, a, st = sector_spots()
    band = (r >= 700) & (r < 800)            # spots at 720 and 760 m
    cats = ["II" if x else "III" for x in band]
    got = infer.smoother_area(b, r, a, st, cats, "III")
    total = 20 * sum(range(35, 245, 20)) + 20 * sum(range(260, 500, 20)) + 40 * sum(range(520, 1000, 40))
    share = 40 * (720 + 760) / total         # = 0.1250, above the 10% limit
    assert got == {"category": "II", "share": round(share, 3), "from_m": 720.0, "within_m": 1000.0}
    # The same land averaged over its ring stays III, which is what hid it before.
    ring = (r >= 500) & (r < 1000)
    z0 = np.where(band, 0.05, 0.5)[ring]
    assert infer.category_of(float(np.exp(np.mean(np.log(z0))))) == "III"


def test_small_or_scattered_smoother_land_is_ignored():
    b, r, a, st = sector_spots()
    # One band of 5%: below the 10% limit.
    thin = ["II" if 720 <= x < 740 else "III" for x in r]
    assert infer.smoother_area(b, r, a, st, thin, "III") is None
    # 20% of the spots, scattered at random: many small plots, no single area of 10%.
    rng = np.random.default_rng(1)
    scattered = ["II" if rng.random() < 0.2 else "III" for _ in r]
    assert infer.smoother_area(b, r, a, st, scattered, "III") is None


def test_sea_counts_within_2km_other_water_within_1km():
    b, r, a, st = sector_spots()
    far = (r >= 1500) & (r < 1700)
    sea = ["0" if x else "III" for x in far]
    got = infer.smoother_area(b, r, a, st, sea, "III")
    assert got["category"] == "0" and got["within_m"] == 2000.0 and got["from_m"] == 1500.0
    lake = ["I" if x else "III" for x in far]
    assert infer.smoother_area(b, r, a, st, lake, "III") is None


def test_infer_site_uses_the_smoother_area(monkeypatch):
    lat0, lon0 = 51.5, -0.12

    def fake_cover(points, decimate=1):
        out = []
        for la, lo in points:
            dy = math.radians(la - lat0) * infer.EARTH_R
            dx = math.radians(lo - lon0) * infer.EARTH_R * math.cos(math.radians(lat0))
            bearing, dist = math.degrees(math.atan2(dx, dy)) % 360, math.hypot(dx, dy)
            in_sector_0 = bearing < 15 or bearing > 345
            out.append(40 if in_sector_0 and 700 <= dist < 800 else 50)
        return np.array(out)

    def no_coast(*a, **k):
        raise OSError("offline")

    monkeypatch.setattr(infer, "elevations", lambda pts, client: [10.0] * len(pts))
    monkeypatch.setattr(infer, "sample_landcover", fake_cover)
    monkeypatch.setattr(infer, "local_land", no_coast)
    monkeypatch.setattr(infer, "shore_distances", lambda lat, lon: ([100.0] * 12, True))
    out = infer.infer_site(lat0, lon0, use_cache=False)
    cats = out["values"]["terrain_category"]["value"]
    assert cats == ["II"] + ["III"] * 11
    first = out["detail"]["sectors"][0]
    assert first["rings"][2]["category"] == "III" and first["smoother_area"]["category"] == "II"
    assert any("000 (II, was III" in i["message"] and i["level"] == "check" for i in out["issues"])
