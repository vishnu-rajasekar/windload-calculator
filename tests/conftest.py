"""No test downloads anything: automatic map layers are off and caches point at a temporary folder."""

import pytest


@pytest.fixture(autouse=True)
def _offline(tmp_path, monkeypatch):
    monkeypatch.setenv("WINDCALC_AUTO_MAPS", "0")
    monkeypatch.setenv("WINDCALC_CACHE", str(tmp_path / "cache"))
