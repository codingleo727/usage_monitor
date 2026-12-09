"""Validate usage snapshots independently of transport and widgets."""

import math
from dataclasses import dataclass
from datetime import datetime


class UsageError(ValueError):
    """A safe, user-facing error without protocol or credential details."""


@dataclass(frozen=True)
class Usage:
    five_hour: float
    weekly: float


def parse_usage(result: object) -> Usage:
    if not isinstance(result, dict):
        raise UsageError("Invalid usage response.")
    buckets = result.get("rateLimitsByLimitId")
    if buckets is not None:
        if not isinstance(buckets, dict):
            raise UsageError("Invalid usage buckets.")
        bucket = buckets.get("codex")
    else:
        bucket = result.get("rateLimits")
    if not isinstance(bucket, dict) or bucket.get("limitId") not in (None, "codex"):
        raise UsageError("Codex usage is unavailable for this account.")
    windows = {}
    for name in ("primary", "secondary"):
        window = bucket.get(name)
        if window is None:
            continue
        if not isinstance(window, dict):
            raise UsageError("Invalid usage window.")
        duration = window.get("windowDurationMins")
        if type(duration) is not int or duration not in (300, 10080):
            continue
        value = window.get("usedPercent")
        if type(value) not in (int, float) or not 0 <= value <= 100 or not math.isfinite(value):
            raise UsageError("Invalid consumption percentage.")
        if duration in windows:
            raise UsageError("Duplicate usage window.")
        windows[duration] = float(value)
    if 300 not in windows or 10080 not in windows:
        raise UsageError("Both usage windows are not currently available.")
    return Usage(windows[300], windows[10080])


@dataclass
class UsageState:
    usage: Usage | None = None
    updated_at: datetime | None = None
    error: str | None = None

    def accept(self, usage: Usage, now: datetime | None = None):
        self.usage = usage
        self.updated_at = now or datetime.now().astimezone()
        self.error = None

    def fail(self, message: str):
        self.error = message
