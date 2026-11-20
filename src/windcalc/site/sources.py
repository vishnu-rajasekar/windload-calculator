"""Free public data the site inference reads. Each entry says what it is, its licence and its
resolution, so every inferred value can name where it came from.

All are free to use with attribution. None is a code wind map: national wind maps are part of
the licensed standards, so the basic wind velocity is typed by the user or read from a map layer
they traced from their own copy (see docs/DATA_SOURCES.md and docs/MAP_LAYERS.md).
"""

from __future__ import annotations

import os

SOURCES = {
    "elevation": {
        "name": "Copernicus DEM GLO-90 via Open-Meteo Elevation API",
        "url": "https://open-meteo.com/en/docs/elevation-api",
        "licence": "Copernicus DEM: free use with attribution; API data CC BY 4.0",
        "resolution": "90 m",
    },
    "landcover": {
        "name": "ESA WorldCover 2021 v200",
        "url": "https://esa-worldcover.org",
        "licence": "CC BY 4.0, (c) ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data",
        "resolution": "10 m",
    },
    "coast": {
        "name": "Natural Earth 1:10m land polygons",
        "url": "https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-land/",
        "licence": "Public domain",
        "resolution": "1:10 million (coast position good to roughly 1 km)",
    },
    "countries": {
        "name": "Natural Earth 1:50m admin 0 countries",
        "url": "https://www.naturalearthdata.com/downloads/50m-cultural-vectors/50m-admin-0-countries-2/",
        "licence": "Public domain",
        "resolution": "1:50 million (for the coverage map only)",
    },
    "vb0_fr": {
        "name": "AREP L'hypercube EC1 GeoJSON (NF EN 1991-1-4/NA wind zones)",
        "url": "https://lhypercube.arep.fr/en/blog/ec1_wind/",
        "licence": "Licence Ouverte 2.0 (Etalab)",
        "resolution": "canton (IGN GEOFLA 1997)",
    },
    "vb0_de": {
        "name": "DIBt Zuordnung der Windzonen nach Verwaltungsgrenzen (2 June 2022) on BKG VG2500 Kreise",
        "url": "https://www.dibt.de/de/wir-bieten/technische-baubestimmungen",
        "licence": "DIBt published list; BKG VG2500 dl-de/by-2-0, (c) GeoBasis-DE / BKG",
        "resolution": "Kreis (highest zone where the list splits a Kreis)",
    },
    "geocode": {
        "name": "OpenStreetMap Nominatim",
        "url": "https://nominatim.org",
        "licence": "ODbL, (c) OpenStreetMap contributors. Max 1 request per second.",
        "resolution": "address",
    },
}

USER_AGENT = "windcalc/0.1 (open-source wind load calculator prototype)"
WORLDCOVER_URL = ("https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
                  "ESA_WorldCover_10m_2021_v200_{tile}_Map.tif")
NE_LAND_URL = "https://naciscdn.org/naturalearth/10m/physical/ne_10m_land.zip"
NE_COUNTRIES_URL = "https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip"
OPEN_METEO_ELEVATION = "https://api.open-meteo.com/v1/elevation"
NOMINATIM = "https://nominatim.openstreetmap.org"


def cache_dir() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    default = os.path.normpath(os.path.join(here, "..", "..", "..", ".cache"))
    path = os.environ.get("WINDCALC_CACHE", default)
    os.makedirs(path, exist_ok=True)
    return path
