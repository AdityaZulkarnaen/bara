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
| Auth | Free `MAP_KEY`, requested with an **email address only** at `https://firms.modaps.eosdis.nasa.gov/api/map_key/` ("Get MAP_KEY"); the key arrives by email. No Earthdata login needed. One key per email; resend/delete via the `/download` login |
| Format | CSV |
| Day range | Use 1–5 days per request. A 10-day MODIS_SP area request for 2015-02-01 returned HTTP 400 on 2026-12-27. |
| Rate limit | **5,000 transactions per 10-minute interval** per key (checked 2026-12-17). Large requests (e.g. 7 days) count as several transactions. Status: `GET /mapserver/mapkey_status/?MAP_KEY={key}` → JSON `transaction_limit`, `current_transactions`, `transaction_interval` |
| Other endpoints | `/api/data_availability/` (which dates exist per source), `/api/missing_data/` (dates with missing satellite data), `/api/countries`, `/api/country/...` |
| Licence | NASA open data policy; credit "NASA FIRMS" |

**Sources to ingest**

| SOURCE | Use |
|---|---|
| `VIIRS_SNPP_NRT`, `VIIRS_NOAA20_NRT`, `VIIRS_NOAA21_NRT` | Near-real-time, 375 m — main signal |
| `MODIS_NRT` | Near-real-time, 1 km — longer history, coarser |
| `VIIRS_SNPP_SP`, `VIIRS_NOAA20_SP`, `VIIRS_NOAA21_SP`, `MODIS_SP` | Standard processing (archive) — consult data availability for each product |

**Indonesia bounding box:** `94.7,-11.2,141.1,6.3` (west, south, east, north). Filter to the
national boundary after load — the box also covers parts of Malaysia, Brunei, Timor-Leste,
Papua New Guinea and the Philippines.

**Columns (VIIRS):** `latitude, longitude, bright_ti4, scan, track, acq_date, acq_time,
satellite, instrument, confidence, version, bright_ti5, frp, daynight`
**Columns (MODIS):** `latitude, longitude, brightness, scan, track, acq_date, acq_time,
satellite, instrument, confidence, version, bright_t31, frp, daynight`

Both SP samples from the NASA FIRMS area API for 2015-01-01 (MODIS and S-NPP)
also contain `type`. The original CSVs are in `tests/fixtures/firms/`.
The NOAA-20 and NOAA-21 archive fixtures are full 2023-03-31 UTC responses from
the NASA FIRMS area API for the same bounding box. Their satellite codes are
`N20` and `N21`. NOAA-21 SP coverage begins on 2023-03-01 per the availability feed.

**Quirks**
- `acq_time` is `HHMM` in UTC, often without a leading zero (`515` = 05:15). Parse carefully.
- `confidence` is `l/n/h` for VIIRS but `0–100` for MODIS. Normalise to a common enum in
  staging, keep the original.
- No stable ID column. Build `detection_key = md5(instrument, satellite, acq_date, acq_time
  padded, round(lat, 5), round(lon, 5))` — instrument, not product, so an unmoved NRT detection
  and its SP replacement share a key. Collisions within one file are a dbt `warn` test
  (`stg_firms__detections`); none in the first 1,463 rows.
- NRT data is later replaced by SP data. Positions and values can change slightly and some
  detections disappear. This is the core "revised data" problem of the project (Phase 2).
- An empty result is a valid CSV with only a header. Do not treat it as an error; do record it.

**Observed on 2026-12-17** (fixtures in `tests/fixtures/firms/`, acq_date 2026-12-16)
- Content type is `text/plain;charset=UTF-8`, not `text/csv` — do not reject on content type.
- `version` carries the product: `2.0NRT` (VIIRS), `6.1NRT` (MODIS).
- `satellite` codes: `N20`, `N21` (VIIRS), `Aqua`, `Terra` (MODIS). `acq_time` unpadded (`453`).
- Row counts for Indonesia's box, one day: NOAA-20 263, NOAA-21 305, MODIS 40, S-NPP 0.
- **`VIIRS_SNPP_NRT` has no data after 2026-11-02** (`/api/data_availability/csv/{key}/ALL`
  reports max_date 2026-11-02; every other NRT source runs to today). Keep polling it — the
  header-only reply costs one transaction — but freshness checks must judge NRT freshness on
  NOAA-20/NOAA-21, not S-NPP. Re-check availability before Phase 2 backfill.

---

## 2. BMKG — 3-day weather forecast (core)

| | |
|---|---|
| What | Forecast for every kelurahan/desa in Indonesia, 3 days ahead |
| Endpoint | `https://www.bmkg.go.id/publik/cuaca/{kode_wilayah_tingkat_iv}` (checked 2026-12-17). The documented `https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4={kode}` now returns **301** to it, via Cloudflare — the client must follow redirects |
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
  The seed is built by `scripts/build_village_seed.py` from `cahyadsn/wilayah` (MIT, codes per
  Kepmendagri 300.2.2-2138/2025): 5 desa in each of 10 peat-heavy regencies, each verified
  against BMKG; coordinates are BMKG's.
- Polling 1 village = 1 request. 60 req/min means ~3,600 villages/hour at most; start with ~50.

**Observed response shape (2026-12-17, fixtures in `tests/fixtures/bmkg/`)**
- Top level: `lokasi` (adm1–adm4, provinsi, kotkab, kecamatan, desa, lat, lon,
  `timezone` as an IANA name, e.g. `Asia/Jakarta`) and `data` (a list with one element).
- `data[0].lokasi` repeats the location but with `timezone` as an offset (`+0700`).
- `data[0].cuaca` is a **list of lists** — one inner list per local calendar day; flatten it.
- One entry every 3 hours; **17–19 entries** per run (~2–3 days ahead), varying by village —
  in the first full run 47 of 50 villages had 19 and 3 had 17. Never assume a fixed count.
- `analysis_date` has **no timezone** (`2026-12-17T12:00:00`); it is UTC (matches the 00/12 UTC
  model runs). `utc_datetime` is `YYYY-MM-DD HH:MM:SS` without a zone; `datetime` is ISO with `Z`.
- Extra fields not in the table above: `datetime`, `wd_deg`, `wd_to`, `vs`, `time_index`, `image`.
- `vs` and `vs_text` were `null` for every entry in all three fixtures — must be nullable.
- **Same run, shifted grid.** At 17:36 UTC on 2026-12-17, 7 of 50 villages returned the same
  `analysis_date` (12:00) with the 3-hour grid moved (valid hours 16/19/22 UTC → 18/21/00) and
  no value changed for any hour present in both. Versions are keyed by
  (`adm4_code`, `valid_at`, `issued_at`), so both grids are kept; features must resample to a
  fixed grid (Phase 4), and `fct_forecast_latest` can mix grids for a village.
- Unknown adm4 code → HTTP 404 with JSON `{"error": true, "statusCode": 404, ...}`
  (fixture `error_404_14.71.01.1001.json`). Not every `PP.KK.CC.1001` code exists.

---

## 3. Administrative boundaries (reference)

| Option | Licence | Notes |
|---|---|---|
| geoBoundaries gbOpen (ADM1 provinces, ADM2 regencies) | ADM1: ODbL 1.0 · ADM2: CC BY 3.0 IGO | Chosen (ADR 0006). Open, but **not** CC BY 4.0 as first assumed |
| GADM | Free for non-commercial use, no redistribution | Fine for a personal project; do not publish the files |
| BIG / Ina-Geoportal | **verify** | Official, best match with Kemendagri codes |

Load once into PostGIS; re-load only when the version changes (store `source_version`).

**geoBoundaries as downloaded on 2026-12-17** (`make boundaries`, metadata saved next to the files)

| Level | boundaryID | Year | Units | Source | Licence | Size |
|---|---|---|---|---|---|---|
| ADM1 | `IDN-ADM1-65028918` | 2017 | 34 | OpenStreetMap, Wambacher | ODbL 1.0 | 15 MB |
| ADM2 | `IDN-ADM2-22746128` | 2020 | 519 | BPS, WFP, OCHA ROAP | CC BY 3.0 IGO | 159 MB |

Quirks: both pre-date the 2022 Papua split (38 provinces today), so BMKG adm4 codes for the new
Papua provinces (91–96 range) will not match a 2017 province polygon — join by geometry, not by
code. ODbL is share-alike for databases: a published derived database must also be ODbL.
Download API: `https://www.geoboundaries.org/api/current/gbOpen/IDN/{ADM1|ADM2}/`.

Found while loading (`make load-boundaries`, 2026-12-17):
- No region codes: ADM1 has `shapeISO` (`ID-RI`), ADM2 has an empty `shapeISO`. Province names
  are in English (`South Sumatra`, `Central Kalimantan`). Keys are geoBoundaries `shapeID`.
- ADM2 contains **two lakes** as units: `Danau` (South Sumatra) and `Danau Toba` (North
  Sumatra). They count toward the 519; `dim_regency` must exclude them.
- One regency's interior point falls outside every province polygon: `Kepulauan Seribu`
  (Jakarta) — the OSM Jakarta polygon leaves out the islands — so the nearest-province fallback
  puts it in Banten. Known, harmless for fires; fix with an override in dbt if it ever matters.
- ~19 % of geometries are MultiPolygon, the rest Polygon; all are stored as MultiPolygon.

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
> Geofisika). Boundaries: geoBoundaries — provinces © OpenStreetMap contributors (ODbL 1.0),
> regencies BPS / OCHA ROAP (CC BY 3.0 IGO).
