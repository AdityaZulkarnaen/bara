# ADR 0003 — H3 grid at resolution 7 as the common spatial unit

- Status: proposed (confirm in Phase 2)
- Date: 2026-12-17

## Context
Sources come at different shapes and resolutions: VIIRS points (~375 m), MODIS points (~1 km),
BMKG forecasts per village, admin and peat polygons, Sentinel rasters. Joining them pairwise
with spatial predicates is slow and hard to reason about.

## Decision
Use Uber's H3 hexagonal grid. Default resolution **7** (average cell area ≈ 5 km²; **verify**
exact figure in H3 docs). Points map to one cell; polygons are filled into cells; forecasts are
assigned from the nearest polled village.

## Alternatives considered
- **Res 8 (~0.7 km²):** closer to VIIRS pixel size but ~7× more cells; heavier for a laptop.
- **Square lat/lon grid:** simpler, but cells vary in area with latitude and have unequal
  neighbour distances.
- **Admin areas only:** too coarse for fire-risk features.

## Consequences
- Every gold fact for space is `cell × time`, which makes features and maps uniform.
- Polygon-to-cell conversion needs care at borders (use cell centroid rule; document it).
- Resolution can be changed later because silver keeps raw coordinates.
