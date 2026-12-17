"""Dagster definitions: ingest → contracts (raw) → dbt, schedules and a failure alert.

Asset keys of the raw landing tables equal the dbt source keys (`raw/firms_detections`, ...),
so dagster-dbt wires lineage automatically: a failed contract step fails its asset and every
dbt model downstream of it is skipped in that run.

The ingest code is plain Python (`bara.ingest.*`); these assets only call it.
"""

import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import dagster as dg
from dagster_dbt import DbtCliResource, DbtProject, dbt_assets

from bara.config import get_settings
from bara.ingest import bmkg, boundaries, firms, raw_loader
from bara.orchestration.alerts import format_failure, send_alert

ROOT = Path(__file__).resolve().parents[3]
DBT_DIR = ROOT / "transform"
FIRMS_DAYS = 2  # yesterday + today (UTC): NRT files for yesterday still grow after midnight

dbt_project = DbtProject(project_dir=DBT_DIR, profiles_dir=DBT_DIR)
dbt_project.prepare_if_dev()


# --- ingest: API → bronze + ops.load_log -------------------------------------------------


@dg.asset(key=["bronze", "firms"], group_name="ingest", kinds={"python"})
def firms_bronze(context: dg.AssetExecutionContext) -> dg.MaterializeResult[Any]:
    """FIRMS NRT for yesterday and today (UTC), every configured product, into bronze."""
    start = datetime.now(UTC).date() - timedelta(days=FIRMS_DAYS - 1)
    outcomes = firms.run(get_settings(), start, FIRMS_DAYS)
    errors = [o for o in outcomes if o.status == "error"]
    for o in errors:
        context.log.error(f"{o.product} {o.day}: {o.detail}")
    if errors:
        raise dg.Failure(f"{len(errors)} FIRMS request(s) failed", allow_retries=True)
    return dg.MaterializeResult(
        metadata={
            "new_files": sum(o.status == "new" for o in outcomes),
            "duplicate_files": sum(o.status == "duplicate" for o in outcomes),
            "new_rows": sum(o.row_count or 0 for o in outcomes if o.status == "new"),
        }
    )


@dg.asset(key=["bronze", "bmkg"], group_name="ingest", kinds={"python"})
def bmkg_bronze(context: dg.AssetExecutionContext) -> dg.MaterializeResult[Any]:
    """BMKG forecasts for every seeded village into bronze (≤ 50 requests/minute)."""
    outcomes = bmkg.run(get_settings())
    errors = [o for o in outcomes if o.status == "error"]
    for o in errors:
        context.log.error(f"{o.adm4}: {o.detail}")
    if errors:
        raise dg.Failure(f"{len(errors)} BMKG village(s) failed", allow_retries=True)
    return dg.MaterializeResult(
        metadata={
            "new_files": sum(o.status == "new" for o in outcomes),
            "duplicate_files": sum(o.status == "duplicate" for o in outcomes),
            "new_entries": sum(o.row_count or 0 for o in outcomes if o.status == "new"),
        }
    )


# --- contracts: bronze → raw.* or ops.quarantine -----------------------------------------


def load_raw(context: dg.AssetExecutionContext, source: str) -> dg.MaterializeResult[Any]:
    results = raw_loader.run([source])
    bad = [r for r in results if r.status in ("failed", "quarantined")]
    for r in bad:
        context.log.error(f"{source} file {r.file_sha256[:12]} {r.status}: {r.reason}")
    if bad:
        # Stop here: downstream dbt models must not build on partial data.
        raise dg.Failure(
            f"{len(bad)} {source} file(s) failed the contract; see ops.quarantine",
            metadata={"files": [f"{r.file_sha256[:12]} {r.status}: {r.reason}" for r in bad]},
        )
    return dg.MaterializeResult(
        metadata={
            "files_loaded": len(results),
            "rows_loaded": sum(r.loaded_rows for r in results),
            "rows_quarantined": sum(r.rejected_rows for r in results),
        }
    )


@dg.asset(key=["raw", "firms_detections"], deps=[firms_bronze], group_name="contracts")
def firms_raw(context: dg.AssetExecutionContext) -> dg.MaterializeResult[Any]:
    """Contract-checked FIRMS records (ADR 0008)."""
    return load_raw(context, "firms")


@dg.asset(key=["raw", "bmkg_forecasts"], deps=[bmkg_bronze], group_name="contracts")
def bmkg_raw(context: dg.AssetExecutionContext) -> dg.MaterializeResult[Any]:
    """Contract-checked BMKG forecast entries (ADR 0008)."""
    return load_raw(context, "bmkg")


@dg.multi_asset(
    specs=[
        dg.AssetSpec(["ref", "province"], group_name="reference"),
        dg.AssetSpec(["ref", "regency"], group_name="reference"),
    ],
)
def ref_boundaries() -> Iterator[dg.MaterializeResult[Any]]:
    """geoBoundaries provinces + regencies (run `make boundaries` first). A no-op when the
    same version is already loaded."""
    if boundaries.main([]) != 0:
        raise dg.Failure("boundary load failed")
    yield dg.MaterializeResult(asset_key=["ref", "province"])
    yield dg.MaterializeResult(asset_key=["ref", "regency"])


# --- dbt ------------------------------------------------------------------------------------


@dbt_assets(manifest=dbt_project.manifest_path, project=dbt_project)
def bara_dbt_assets(context: dg.AssetExecutionContext, dbt: DbtCliResource) -> Iterator[Any]:
    yield from dbt.cli(["build"], context=context).stream()


# --- jobs and schedules ---------------------------------------------------------------------

firms_pipeline = dg.define_asset_job(
    "firms_pipeline",
    selection=dg.AssetSelection.assets(firms_bronze)
    | dg.AssetSelection.assets(firms_raw).downstream(),
    description="FIRMS → bronze → contracts → dbt models that depend on detections.",
)
bmkg_pipeline = dg.define_asset_job(
    "bmkg_pipeline",
    selection=dg.AssetSelection.assets(bmkg_bronze)
    | dg.AssetSelection.assets(bmkg_raw).downstream(),
    description="BMKG → bronze → contracts → dbt models that depend on forecasts.",
)
full_rebuild = dg.define_asset_job(
    "full_rebuild",
    selection=dg.AssetSelection.assets(bara_dbt_assets),
    description="Every dbt seed, model and test (no fetching).",
)

firms_schedule = dg.ScheduleDefinition(
    name="firms_every_3h",
    job=firms_pipeline,
    cron_schedule="15 */3 * * *",
    execution_timezone="UTC",
)
# BMKG runs at 00 and 12 UTC; publication lag is not documented, so fetch ~4 h later.
bmkg_schedule = dg.ScheduleDefinition(
    name="bmkg_twice_daily",
    job=bmkg_pipeline,
    cron_schedule="0 4,16 * * *",
    execution_timezone="UTC",
)


@dg.run_failure_sensor(default_status=dg.DefaultSensorStatus.RUNNING)
def alert_on_failure(context: dg.RunFailureSensorContext) -> None:
    """Post every failed run to ALERT_WEBHOOK_URL (Discord/Slack)."""
    run = context.dagster_run
    error = context.failure_event.message if context.failure_event else None
    message = format_failure(run.job_name, run.run_id, error, os.environ.get("DAGSTER_UI_URL"))
    send_alert(get_settings().alert_webhook_url.get_secret_value(), message)


defs = dg.Definitions(
    assets=[firms_bronze, bmkg_bronze, firms_raw, bmkg_raw, ref_boundaries, bara_dbt_assets],
    jobs=[firms_pipeline, bmkg_pipeline, full_rebuild],
    schedules=[firms_schedule, bmkg_schedule],
    sensors=[alert_on_failure],
    resources={"dbt": DbtCliResource(project_dir=dbt_project)},
)
