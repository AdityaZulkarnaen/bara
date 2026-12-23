# Bara dashboard

Open the [live dashboard](https://bara-dun.vercel.app/) or run `npm ci` and
`npm run dev -- -p 3100` here with Node 22. Open http://localhost:3100.
This port leaves 3000 available for Dagster.

For a production build with the bundled sample, leave Supabase variables unset,
run `npm run build`, then `npm start -- -p 3100`. In another terminal with
Chrome installed, run `node check.mjs`. The test covers desktop and mobile
and updates the screenshots. Run `node check.mjs --production` to test the public
deployment and verify that it reads Supabase without replacing the screenshots.

## Publishing

1. Apply ../supabase/migrations/202612230001_dashboard.sql to a dedicated Supabase
   project. The public API exposes one read-only row to anonymous visitors.
2. Set SUPABASE_URL and SUPABASE_SECRET_KEY in the private VPS environment file.
   Only the publisher needs the secret. The systemd unit reads the file on each run.
   Run sudo systemctl start bara@firms and inspect journalctl -u bara@firms.
3. On Vercel use dashboard as the Next.js project root. Set SUPABASE_URL and
   SUPABASE_PUBLISHABLE_KEY. Check the dashboard reports Supabase and compare
   the UTC totals to gold.fct_hotspot_daily_regency. The read cache lasts five minutes.

The VPS exporter replaces a single JSONB document after each successful dbt build.
It includes up to 30 UTC dates and the nearest forecast per village at export.
An absent region on a fetched day has zero detections. Missing days stay absent.
Public data excludes request URLs, file paths, and credentials.
The bundled archive is shown explicitly if credentials are missing or a read fails.
To regenerate the province SVG paths after boundary changes, run
.venv/bin/python deploy/vps/export.py --map on the VPS and copy provinces.json
to this directory. The SVG uses the same projection as the point markers.

Sources include NASA FIRMS, BMKG and geoBoundaries gbOpen.
ADM1 © OpenStreetMap contributors (ODbL 1.0). ADM2 BPS / OCHA ROAP (CC BY 3.0 IGO).

## Relief map

Leaflet uses EPSG:4326 with the bundled image and district TopoJSON.
The choropleth counts daily detections per regency or city (0, 1–3, 4–9, 10+).
These are display intervals, not fire risk classifications. Layer colors are saved
in the browser. Selecting a district on the map opens its ranking page.
Selecting a ranked district zooms to its boundary. The home control restores the
province or national extent. Rankings show five results and weather shows ten
per page. Filtering, totals and CSV exports use all matching rows.

To refresh the boundary file after updating the reference data, from this directory run
`psql -XAt -v ON_ERROR_STOP=1 -f regions.sql | node regions.mjs` with the source
PostGIS connection configured in the environment. The script verifies the IDs against
snapshot.json before writing public/districts.topo.json. Use the corresponding
snapshot when administrative boundaries change.

The bundled WebP is a shaded elevation map derived from [Mapzen Terrain Tiles](https://registry.opendata.aws/terrain-tiles/).
After updating the province outlines, run `node terrain.mjs` from this directory with
Node 22 and curl installed. The generator caches zoom level 6 Terrarium tiles in
the OS temporary directory, reprojects them and shades the land by slope.
The browser uses the local texture and district polygons. Zooming changes the
view, never the precision of the district totals.

[Terrain attribution](https://github.com/tilezen/joerd/blob/master/docs/attribution.md)
includes global ETOPO1 from NOAA, GMTED2010 and SRTM courtesy of the U.S. Geological
Survey, and Australian terrain © Commonwealth of Australia (Geoscience Australia) 2017.
