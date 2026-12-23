import json
from datetime import UTC, datetime, timedelta

from bara.orchestration.audit import FINISH, START, audit, slots

DAY = datetime(2026, 12, 23, 12, 15, tzinfo=UTC)


def event(kind: str, run: str = "first", delay: int = 30) -> str:
    return json.dumps(
        {
            "INVOCATION_ID": run,
            "UNIT": "bara@firms.service",
            "MESSAGE_ID": kind,
            "MESSAGE": "Dashboard exported 2 days published" if kind == "publish" else "",
            "__REALTIME_TIMESTAMP": str(int((DAY.timestamp() + delay) * 1e6)),
        }
    )


def test_exact_schedule_across_midnight() -> None:
    schedule = list(slots(DAY))
    assert schedule[0] == (DAY, "firms")
    assert schedule[2] == (DAY.replace(hour=16, minute=0), "bmkg")
    assert len(schedule) == 140
    assert sum(source == "bmkg" for _, source in schedule) == 28


def test_require_same_invocation_and_detection_of_retries() -> None:
    now = DAY + timedelta(hours=1)
    run = [event(START), event("publish"), event(FINISH)]
    assert audit(run, DAY, now)[0][2] == "ok"
    assert audit([*run, event(START, "retry")], DAY, now)[0][2] == "multiple starts"
    assert audit([run[0], run[2], event("publish", "other")], DAY, now)[0][2] == "no publication"
    assert audit(run[:-1], DAY, now)[0][2] == "incomplete"
    assert audit([event(START, delay=600)], DAY, now)[0][2] == "missing"
    assert audit([], DAY, DAY)[0][2] == "pending"


def test_complete_window_with_service_and_application_events() -> None:
    events = []
    for due, source in slots(DAY):
        invocation = due.isoformat()
        for kind in (START, FINISH):
            record = json.loads(event(kind, invocation))
            record["__REALTIME_TIMESTAMP"] = str(int(due.timestamp() * 1e6))
            record["UNIT"] = f"bara@{source}.service"
            events.append(json.dumps(record))
        events.append(
            json.dumps(
                {
                    "_SYSTEMD_INVOCATION_ID": invocation,
                    "MESSAGE": "Dashboard exported 14 days published",
                }
            )
        )
    results = audit(events, DAY, DAY + timedelta(days=14))
    assert len(results) == 140 and all(status == "ok" for _, _, status in results)
