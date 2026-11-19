"""Address search and reverse lookup with OpenStreetMap Nominatim (only on a user's request).

Nominatim's usage policy: at most one request per second and an identifying user agent. The
agent names the software only, never the user.
"""

from __future__ import annotations

import threading
import time
from typing import Dict, List

import httpx

from .sources import NOMINATIM, USER_AGENT

_lock = threading.Lock()
_last = [0.0]


def _get(path: str, params: Dict) -> httpx.Response:
    with _lock:
        wait = 1.05 - (time.monotonic() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.monotonic()
        with httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT}) as c:
            r = c.get(NOMINATIM + path, params={**params, "format": "jsonv2"})
    r.raise_for_status()
    return r


def search(q: str, limit: int = 5) -> List[Dict]:
    rows = _get("/search", {"q": q, "limit": limit, "addressdetails": 1}).json()
    return [{"label": r["display_name"], "lat": float(r["lat"]), "lon": float(r["lon"])} for r in rows]


def reverse(lat: float, lon: float) -> Dict:
    r = _get("/reverse", {"lat": lat, "lon": lon, "zoom": 18, "addressdetails": 1}).json()
    a = r.get("address", {})
    return {"label": r.get("display_name", ""),
            "street": " ".join(x for x in (a.get("house_number"), a.get("road")) if x),
            "postcode": a.get("postcode", ""),
            "city": a.get("city") or a.get("town") or a.get("village") or "",
            "country": a.get("country", ""), "country_code": (a.get("country_code") or "").upper()}
