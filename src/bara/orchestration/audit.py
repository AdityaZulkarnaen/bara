"""Audit a 14-day UTC schedule using systemd journal JSON on stdin."""

import argparse
import json
import sys
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta

# systemd message IDs for a unit starting and completing successfully.
START = "7d4958e842da4a758f6c1cdc7b36dcc5"
FINISH = "39f53479d3a045ac8e11786248231fbf"
WINDOW = timedelta(days=14)
GRACE = timedelta(minutes=2)  # allow systemd timer coalescing
TIMEOUT = timedelta(minutes=45)


def slots(start: datetime) -> Iterator[tuple[datetime, str]]:
    hour = start.replace(minute=0, second=0, microsecond=0)
    while hour < start + WINDOW:
        if hour.hour % 3 == 0:
            due = hour + timedelta(minutes=15)
            if start <= due < start + WINDOW:
                yield due, "firms"
        if hour.hour in (4, 16) and start <= hour:
            yield hour, "bmkg"
        hour += timedelta(hours=1)


def audit(lines: Iterable[str], start: datetime, now: datetime) -> list[tuple[datetime, str, str]]:
    """Require a timely start, publication and successful end for the same invocation."""
    starts: list[tuple[datetime, str, str]] = []
    published: set[str] = set()
    finished: set[str] = set()
    for line in lines:
        event = json.loads(line)
        run = event.get("INVOCATION_ID") or event.get("_SYSTEMD_INVOCATION_ID")
        if not run:
            continue
        message = event.get("MESSAGE_ID")
        text = str(event.get("MESSAGE", ""))
        if message == START:
            when = datetime.fromtimestamp(int(event["__REALTIME_TIMESTAMP"]) / 1e6, UTC)
            starts.append((when, event.get("UNIT"), run))
        elif message == FINISH:
            finished.add(run)
        elif text.startswith("Dashboard exported ") and text.endswith(" published"):
            published.add(run)

    report = []
    for due, source in slots(start):
        if due > now:
            break
        matches = [
            run
            for when, unit, run in starts
            if unit == f"bara@{source}.service" and due <= when < due + GRACE
        ]
        if len(matches) > 1:
            status = "multiple starts"
        elif not matches:
            status = "missing" if now >= due + GRACE else "pending"
        elif matches[0] not in finished:
            status = "incomplete" if now >= due + TIMEOUT + GRACE else "pending"
        else:
            status = "ok" if matches[0] in published else "no publication"
        report.append((due, source, status))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=datetime.fromisoformat, required=True)
    start = parser.parse_args().start
    if start.tzinfo is None:
        parser.error("include the UTC offset, e.g. 2026-12-23T12:15Z")
    start = start.astimezone(UTC)
    now = datetime.now(UTC)
    report = audit(sys.stdin, start, now)
    passed = 0
    for due, source, status in report:
        if status == "ok":
            passed += 1
        else:
            print(due.isoformat(), source, status)
    print(f"{passed}/{len(report)} elapsed slots verified, 140 expected in 14 days")
    print("Review operator interventions separately. Journal gaps cannot prove success.")
    if any(status not in {"ok", "pending"} for _, _, status in report):
        return 1
    return 0 if now >= start + WINDOW and passed == 140 else 2


if __name__ == "__main__":
    raise SystemExit(main())
