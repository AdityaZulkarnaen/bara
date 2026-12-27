"""Budgeted R2 Standard access. No network at import, status or initialization."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import botocore.session
from botocore.config import Config
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from lakehouse.warehouse import utc

# One ledger per checkout, shared across all warehouse roots, clients and buckets.
LEDGER = Path(__file__).resolve().parents[1] / "data" / "r2-budget.sqlite"
CAP = {"class_a": 800_000, "class_b": 8_000_000, "storage_bytes": 8_000_000_000}


class BudgetBlockedError(RuntimeError):
    """No request may leave the process."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="BARA_R2_", extra="ignore")
    endpoint: str = ""
    bucket: str = ""
    access_key_id: SecretStr = SecretStr("")
    secret_access_key: SecretStr = SecretStr("")

    def check(self) -> None:
        if not re.fullmatch(r"https://[a-f0-9]{32}\.r2\.cloudflarestorage\.com", self.endpoint):
            raise BudgetBlockedError("missing or invalid R2 endpoint")
        if not re.fullmatch("[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", self.bucket):
            raise BudgetBlockedError("missing or invalid R2 bucket")
        if not self.access_key_id or not self.secret_access_key:
            raise BudgetBlockedError("missing R2 credentials")


def initialize(endpoint: str, until: datetime, usage: dict[str, int]) -> None:
    """Explicit upper bounds for all account usage so far. Never reset a live window."""
    now = datetime.now(UTC)
    if until.tzinfo is None or not now < until <= now + timedelta(days=31):
        raise BudgetBlockedError("use the current billing period end in UTC")
    if usage.keys() != CAP.keys() or any(type(n) is not int or n < 0 for n in usage.values()):
        raise BudgetBlockedError("invalid usage bounds")
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(LEDGER)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""create table if not exists periods(
            started integer primary key, expires integer not null, endpoint text not null,
            class_a integer not null, class_b integer not null, storage_bytes integer not null
        ) strict""")
        if db.execute("select 1 from periods where expires>?", (now.timestamp(),)).fetchone():
            raise BudgetBlockedError("budget already initialized for an active period")
        db.execute(
            "insert into periods values(?,?,?,?,?,?)",
            (int(now.timestamp()), int(until.timestamp()), endpoint, *(usage[k] for k in CAP)),
        )


def budget(endpoint: str, method: str | None = None, size: int = 0) -> dict[str, Any]:
    """Charge before every wire attempt. No release on timeout, error or overwrite."""
    if not LEDGER.is_file():
        raise BudgetBlockedError("account usage has not been initialized")
    if method not in (None, "PUT", "GET") or type(size) is not int or size < 0:
        raise BudgetBlockedError("unsupported operation or unknown upload size")
    with closing(sqlite3.connect(LEDGER.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("select * from periods order by started desc limit 1").fetchone()
        now = datetime.now(UTC).timestamp()
        if not row or row["endpoint"] != endpoint or not row["started"] <= now < row["expires"]:
            raise BudgetBlockedError("missing, mismatched or expired account usage")
        used = {k: row[k] for k in CAP}
        if any(n < 0 for n in used.values()):
            raise BudgetBlockedError("invalid ledger")
        stopped = any(used[k] >= CAP[k] for k in CAP)
        if method:
            used["class_a" if method == "PUT" else "class_b"] += 1
            used["storage_bytes"] += size
            if stopped or any(used[k] > CAP[k] for k in CAP):
                raise BudgetBlockedError("80% R2 budget reached or request would exceed it")
            db.execute(
                """update periods set class_a=?, class_b=?, storage_bytes=?
                          where started=?""",
                (*used.values(), row["started"]),
            )
        return {
            "blocked": any(used[k] >= CAP[k] for k in CAP),
            "used_upper_bound": used,
            "limits": CAP,
            "expires": datetime.fromtimestamp(row["expires"], UTC).isoformat(),
        }


class R2:
    """Only single-object reads and writes. SDK retries and redirects also pass the guard."""

    def __init__(self, settings: Settings) -> None:
        settings.check()
        self.endpoint = settings.endpoint
        self.bucket = settings.bucket
        self._client = botocore.session.get_session().create_client(
            "s3",
            endpoint_url=self.endpoint,
            region_name="auto",
            aws_access_key_id=settings.access_key_id.get_secret_value(),
            aws_secret_access_key=settings.secret_access_key.get_secret_value(),
            config=Config(
                s3={"addressing_style": "path"},
                retries={"total_max_attempts": 1},
                request_checksum_calculation="when_required",
                connect_timeout=5,
                read_timeout=30,
            ),
        )
        self._client.meta.events.register("before-send.s3", self._reserve)

    def _reserve(self, request: Any, **kwargs: Any) -> None:
        url = urlsplit(request.url)
        if f"{url.scheme}://{url.netloc}" != self.endpoint or not url.path.startswith(
            f"/{self.bucket}/"
        ):
            raise BudgetBlockedError("unexpected R2 destination")
        size = 0
        if request.method == "PUT":
            if request.headers.get("x-amz-storage-class") not in (b"STANDARD", "STANDARD"):
                raise BudgetBlockedError("R2 Standard required")
            size = int(request.headers.get("Content-Length", -1))
        budget(self.endpoint, request.method, size)

    def put(self, key: str, data: bytes) -> None:
        self._client.put_object(
            Bucket=self.bucket, Key=key, Body=data, StorageClass="STANDARD", IfNoneMatch="*"
        )

    def get(self, key: str) -> bytes:
        with closing(self._client.get_object(Bucket=self.bucket, Key=key)["Body"]) as body:
            return bytes(body.read())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status")
    start = commands.add_parser("init")
    start.add_argument("--until", required=True, type=utc)
    for key in CAP:
        start.add_argument("--" + key.replace("_", "-"), required=True, type=int)
    args = parser.parse_args()
    try:
        settings = Settings()
        settings.check()
        if args.action == "init":
            initialize(settings.endpoint, args.until, {k: getattr(args, k) for k in CAP})
        print(json.dumps(budget(settings.endpoint)))
    except (BudgetBlockedError, sqlite3.Error) as exc:
        parser.exit(1, json.dumps({"blocked": True, "reason": str(exc), "limits": CAP}) + "\n")


if __name__ == "__main__":
    main()
