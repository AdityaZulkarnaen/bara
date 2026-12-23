# Bara dashboard

Run npm ci and npm run dev in this directory. Open http://localhost:3000.
For the bundled December 2026 sample, run npm run build, then
npm start -- -p 3100 and node check.mjs in another terminal with Chrome installed.
The smoke test checks both viewport sizes and updates the screenshots.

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
