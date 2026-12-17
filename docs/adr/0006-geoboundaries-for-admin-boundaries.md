# ADR 0006 — geoBoundaries gbOpen for province and regency boundaries

- Status: accepted
- Date: 2026-12-17

## Context
Hotspots must be counted per regency (`fct_hotspot_daily_regency`), so Phase 1 needs province
(ADM1) and regency (ADM2) polygons in PostGIS. The repo is public, so the licence must allow
redistribution of derived tables and screenshots. `DATA_SOURCES.md` assumed geoBoundaries was
CC BY 4.0; checking the API on 2026-12-17 showed otherwise.

## Decision
Use geoBoundaries **gbOpen** for Indonesia:
- ADM1 `IDN-ADM1-65028918` — OpenStreetMap, 2017, 34 provinces, **ODbL 1.0**.
- ADM2 `IDN-ADM2-22746128` — BPS / WFP / OCHA ROAP, 2020, 519 regencies, **CC BY 3.0 IGO**.

Files are downloaded by `scripts/download_boundaries.sh` into `data/reference/` (git-ignored)
with the API metadata and a sha256, never committed. Credit both sources in the README and the
dashboard footer.

## Alternatives considered
- **GADM:** better-known, but non-commercial and no redistribution — a poor fit for a public repo.
- **BIG / Ina-Geoportal:** official and matches Kemendagri codes, but licence and download
  method not yet verified. Revisit if code-based joins to BMKG adm4 become important.
- **geoBoundaries gbHumanitarian / gbAuthoritative:** same underlying OCHA data for ADM2;
  gbOpen is the release with the clearest open licences.

## Consequences
- ODbL is share-alike: if a derived database of provinces is published, it must be ODbL too.
  Publishing counts and maps is fine with attribution.
- Both layers pre-date the 2022 Papua split (38 provinces now). Joins to BMKG villages go
  through geometry (point in polygon), not region codes.
- Province (OSM) and regency (BPS) borders come from different sources and will not line up
  exactly; regency → province is assigned when loading.

## Amendment (2026-12-17, implementation)
Regency → province uses the province containing `ST_PointOnSurface(regency)`, falling back to
the nearest province, instead of largest overlap: one indexed point-in-polygon test per
regency instead of intersecting full polygons. 518 of 519 regencies fall inside a province;
the one that does not (`Kepulauan Seribu` → Banten) is listed in `DATA_SOURCES.md`.
