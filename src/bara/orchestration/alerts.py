"""Failure alerts to a chat webhook (Discord or Slack).

The webhook URL is a secret (it embeds a token): it is never logged or put in an error message.
With no `ALERT_WEBHOOK_URL`, alerts are only logged.
"""

from __future__ import annotations

import logging
from urllib.parse import urlparse

import httpx

log = logging.getLogger(__name__)

MAX_CHARS = 1900  # Discord's content limit is 2000


def format_failure(job: str, run_id: str, error: str | None, ui_url: str | None = None) -> str:
    lines = [f"🔥 Bara pipeline failed: `{job}`", f"run `{run_id}`"]
    if error:
        first = error.strip().splitlines()
        lines.append("> " + (first[0] if first else error)[:500])
    if ui_url:
        lines.append(f"{ui_url.rstrip('/')}/runs/{run_id}")
    return "\n".join(lines)[:MAX_CHARS]


def payload_for(webhook_url: str, message: str) -> dict[str, str]:
    host = urlparse(webhook_url).hostname or ""
    if host.endswith("discord.com") or host.endswith("discordapp.com"):
        return {"content": message}
    if host.endswith("slack.com"):
        return {"text": message}
    return {"content": message, "text": message}


def send_alert(
    webhook_url: str, message: str, *, transport: httpx.BaseTransport | None = None
) -> bool:
    """Post `message`. Returns True if delivered. Never raises: alerting must not mask the
    original failure."""
    if not webhook_url:
        log.warning("ALERT_WEBHOOK_URL not set; alert only logged:\n%s", message)
        return False
    try:
        with httpx.Client(timeout=10, transport=transport) as client:
            response = client.post(webhook_url, json=payload_for(webhook_url, message))
    except httpx.HTTPError as exc:
        log.error("alert webhook unreachable (%s)", type(exc).__name__)
        return False
    if response.status_code >= 300:
        log.error("alert webhook answered HTTP %s", response.status_code)
        return False
    return True
