# Data sources

| Used for | Source | Licence | Notes |
| --- | --- | --- | --- |
| Ground height | Copernicus DEM GLO-90 via the Open-Meteo Elevation API | free with attribution (Copernicus); API data CC BY 4.0 | 90 m grid. Also sampled at 500, 1000 and 2000 m to flag hills. |
| Land cover | ESA WorldCover 2021 v200 | CC BY 4.0, (c) ESA WorldCover project 2021, contains modified Copernicus Sentinel data | 10 m. Read over HTTP from the public bucket, only the window needed. |
| Coastline | Natural Earth 1:10m land polygons | public domain | Coast position good to about 1 km. Downloaded once into `.cache/`. |
| Address search | OpenStreetMap Nominatim | ODbL, (c) OpenStreetMap contributors | Only on a user's search or click. One request per second at most. The user agent names the software, never the user. |
| Base map | OpenFreeMap (Positron style), OpenStreetMap data | ODbL | Same tile source family as Multitude. |
| Country outlines (coverage page) | Natural Earth 1:50m admin 0 countries | public domain | Downloaded once into `.cache/`. |
| vb,0 France | AREP L'hypercube EC1 GeoJSON (NF EN 1991-1-4/NA zones) | Licence Ouverte 2.0 | Automatic map layer. |
| vb,0 Germany | DIBt list of wind zones by administrative area (2 June 2022) on BKG VG2500 Kreis outlines | DIBt published list; BKG dl-de/by-2-0, (c) GeoBasis-DE / BKG | Automatic map layer, per Kreis, highest zone where the list splits a Kreis. |

## What is not shipped, and why

**Wind maps (vb,0 or vb,map).** These are figures in each national annex, which is a licensed standard (BSI, NSAI, DIN, BIS ...). Tools like the Dlubal map have their own licences. Copying or digitising those maps into this project is not covered by a normal user licence, so none are shipped. You can trace the map from your own copy into a map layer in `data/licensed/maps/` (ignored by git); the app then reads the value at every site. See [MAP_LAYERS.md](MAP_LAYERS.md). Later, an open extreme wind dataset (for example DTU's 50 year return wind atlas, CC BY 4.0) could show a rough check value next to it, clearly labelled as not the code value.

**UK exposure factor charts (Figures NA.7 and NA.8).** Same reason. If your licence allows it for your own use, digitise the charts into `data/licensed/uk_na_exposure.json` (git ignores that folder). The format is in `data/uk_na_exposure.template.json`: rows by effective height z, columns by distance (km to the shore for ce, km inside town for ce,T), values read from the charts. The UK path then completes qp and records "stated" with your source note.

## Terrain categories from land cover

Typical roughness length z0 used for each WorldCover class: tree cover 0.5 m, shrubland 0.1, grassland 0.03, cropland 0.05, built-up 0.5, bare 0.01, snow and ice 0.003, water 0.0003 at sea and 0.01 inland, wetland 0.03, mangroves 0.5, moss 0.01. A ring's z0 is the log-average of its samples; the category is the nearest Table 4.1 category (limits at the geometric means between neighbouring z0 values). Built-up land maps to III, never IV, because land cover cannot see building heights; IV is less onerous, so this errs on the safe side and is flagged.
