# Data Sources — Bara

Check this file before touching an ingester. If a source behaves differently from what is
written here, fix this file first. Facts marked **verify** were not confirmed at the time of
writing (December 2026).

---

## 1. NASA FIRMS — active fire detections (core)

| | |
|---|---|
| What | Satellite fire/hotspot detections (points) from VIIRS and MODIS |
| Endpoint | `https://firms.modaps.eosdis.nasa.gov/api/area/csv/{MAP_KEY}/{SOURCE}/{west,south,east,north}/{DAY_RANGE}[/{YYYY-MM-DD}]` |
| Auth | Free `MAP_KEY` (needs a NASA Earthdata login) |
| Format | CSV |
| Day range | 1–10 days per request |
| Rate limit | Per-`MAP_KEY` transaction quota; check with the `map_key` status endpoint. **verify** the exact number and design the rate limiter to be configurable |
| Other endpoints | `/api/data_availability/` (which dates exist per source), `/api/missing_data/` (dates with missing satellite data), `/api/countries`, `/api/country/...` |
| Licence | NASA open data policy; credit "NASA FIRMS" |

**Sources to ingest**

| SOURCE | Use |
|---|---|
| `VIIRS_SNPP_NRT`, `VIIRS_NOAA20_NRT`, `VIIRS_NOAA21_NRT` | Near-real-time, 375 m — main signal |
| `MODIS_NRT` | Near-real-time, 1 km — longer history, coarser |
| `VIIRS_SNPP_SP`, `VIIRS_NOAA20_SP`, `MODIS_SP` | Standard processing (archive) — replaces NRT later; Phase 2 backfill |

**Indonesia bounding box:** `94.7,-11.2,141.1,6.3` (west, south, east, north). Filter to the
national boundary after load — the box also covers parts of Malaysia, Brunei, Timor-Leste,
Papua New Guinea and the Philippines.

**Columns (VIIRS):** `latitude, longitude, bright_ti4, scan, track, acq_date, acq_time,
satellite, instrument, confidence, version, bright_ti5, frp, daynight`
**Columns (MODIS):** `latitude, longitude, brightness, scan, track, acq_date, acq_time,
satellite, instrument, confidence, version, bright_t31, frp, daynight`

**Quirks**
- `acq_time` is `HHMM` in UTC, often without a leading zero (`515` = 05:15). Parse carefully.
- `confidence` is `l/n/h` for VIIRS but `0–100` for MODIS. Normalise to a common enum in
  staging, keep the original.
- No stable ID column. Build `detection_key = hash(source, satellite, acq_date, acq_time,
  round(lat, 5), round(lon, 5))`. Document collisions if any are found.
- NRT data is later replaced by SP data. Positions and values can change slightly and some
  detections disappear. This is the core "revised data" problem of the project (Phase 2).
- An empty result is a valid CSV with only a header. Do not treat it as an error; do record it.

---

## 2. BMKG — 3-day weather forecast (core)

| | |
|---|---|
| What | Forecast for every kelurahan/desa in Indonesia, 3 days ahead |
| Endpoint | `https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4={kode_wilayah_tingkat_iv}` (also documented as `https://www.bmkg.go.id/publik/cuaca/{kode}`) |
| Auth | None |
| Format | JSON |
| Update | Twice a day |
| Rate limit | 60 requests per minute per IP |
| Licence | Must credit BMKG as the source in the app/system |

**Fields used:** `utc_datetime`, `local_datetime`, `t` (°C), `hu` (%), `weather`,
`weather_desc`, `weather_desc_en`, `ws` (km/h), `wd`, `tcc` (%), `vs_text` (km),
`analysis_date` (forecast production time, UTC).

**Quirks**
- `analysis_date` is the forecast's issue time → use it as `issued_at`. This is what makes
  point-in-time features possible. If it is ever missing, fall back to `_fetched_at` and flag it.
- Only future hours are returned. History exists only if we keep every run — the source keeps none.
- `adm4` codes follow the Kemendagri region code format `PP.KK.CC.DDDD`. Keep a seed table
  `seed_villages.csv` with the villages to poll and their province/regency.
- Polling 1 village = 1 request. 60 req/min means ~3,600 villages/hour at most; start with ~50.

---

## 3. Administrative boundaries (reference)

| Option | Licence | Notes |
|---|---|---|
| geoBoundaries (ADM1 provinces, ADM2 regencies) | CC BY 4.0 | Preferred — open licence |
| GADM | Free for non-commercial use, no redistribution | Fine for a personal project; do not publish the files |
| BIG / Ina-Geoportal | **verify** | Official, best match with Kemendagri codes |

Load once into PostGIS; re-load only when the version changes (store `source_version`).

---

## 4. Peatland map (Phase 2)

Candidate sources (licence **verify** before use; do not commit the files if redistribution
is not allowed):
- National peatland map from the Ministry of Environment and Forestry / BRGM.
- Global peatland datasets (e.g. Global Peatlands Map).

Used only as a static layer: share of each H3 cell that is peat.

---

## 5. Sentinel-2 (Phase 5)

Copernicus Data Space Ecosystem, free account. Used for burned-area index (dNBR) over a few
regencies. Large rasters — process per tile and keep only cell-level aggregates.

---

## 6. GAMAFORCE drone data (Phase 5, needs permission)

Flight logs (lat, lon, alt, heading) and imagery from GAMAFORCE UGM. Only with written
permission from the team. Never commit raw imagery or flight logs to the public repo.

---

## Attribution block (README and dashboard footer)

> Fire data: NASA FIRMS. Weather forecasts: BMKG (Badan Meteorologi, Klimatologi, dan
> Geofisika). Boundaries: geoBoundaries (CC BY 4.0).
