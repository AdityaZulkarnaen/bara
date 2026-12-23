"""Export only public fields. Run from the repository root with the Bara venv."""

import json
import os
import sys
from pathlib import Path

import httpx

from bara.db.connection import connect

SQL = """
select json_build_object(
  'generated', now(),
  'fresh', (select json_object_agg(source, latest) from (
    select source, max(fetched_at) latest from ops.load_log
    where status='loaded' and source in ('firms','bmkg') group by source
  ) s),
  'regions', (select json_agg(r order by name) from (
    select regency_id id, regency_name name, province_name province,
      round(st_x(pt)::numeric,3) lon, round(st_y(pt)::numeric,3) lat
    from gold.dim_regency cross join lateral st_pointonsurface(geom_simplified) pt
  ) r),
  'days', (select json_object_agg(date_utc, counts) from (
    select date_utc, coalesce(json_object_agg(regency_id, json_build_array(
      hotspot_count, high_conf_count, round(sum_frp_mw::numeric,1)
    )) filter(where hotspot_count>0),'{}') counts
    from gold.fct_hotspot_daily_regency
    where date_utc >= (now() at time zone 'UTC')::date - 29 group by date_utc
  ) d),
  'weather', (select json_agg(w order by village) from (
    select distinct on (adm4_code) adm4_code code, village_name village,
      regency_name_kemendagri district, valid_at valid, temperature_c temp,
      humidity_pct humidity, wind_speed_kmh wind
    from gold.fct_forecast_latest join gold.dim_village using (adm4_code)
    where valid_at >= now() order by adm4_code, valid_at
  ) w)
)
"""
MAP = """
select json_agg(json_build_object('name', province_name, 'path',
  st_assvg(st_scale(st_translate(st_simplifyPreserveTopology(
    geom_simplified,0.025),-94,-7),20,20),0,1)))
from gold.dim_province
"""


def main():
    with connect() as conn:
        payload = conn.execute(SQL).fetchone()[0]
        if not payload["days"] or not payload["regions"] or not payload["fresh"]:
            raise ValueError("Incomplete gold tables")
        if "--map" in sys.argv:
            Path("provinces.json").write_text(json.dumps(conn.execute(MAP).fetchone()[0]))
    path = Path("snapshot.json")
    path.with_suffix(".tmp").write_text(json.dumps(payload, separators=(",", ":")))
    path.with_suffix(".tmp").replace(path)
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")
    if url or key:
        if not url or not key or not url.startswith("https://"):
            raise ValueError("Configure both Supabase variables")
        response = httpx.post(
            url.rstrip("/") + "/rest/v1/bara_dashboard",
            headers={"apikey": key, "Prefer": "resolution=merge-duplicates"},
            json={"id": 1, "payload": payload},
            timeout=30,
        )
        response.raise_for_status()
    print("Dashboard exported", len(payload["days"]), "days", "published" if url else "local")


if __name__ == "__main__":
    main()
