"""Cron helpers for the worker and doctor."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


class CronError(ValueError):
    pass


def _field_matches(field: str, value: int, low: int, high: int) -> bool:
    field = (field or "").strip()
    if field in {"*", "?"}:
        return True
    for part in field.split(","):
        part = part.strip()
        if not part:
            continue
        step = 1
        if "/" in part:
            part, _, step_text = part.partition("/")
            if not step_text.isdigit() or int(step_text) <= 0:
                raise CronError(f"bad step: {field}")
            step = int(step_text)
        if part in {"*", "?"}:
            start, end = low, high
        elif "-" in part:
            a, _, b = part.partition("-")
            if not a.isdigit() or not b.isdigit():
                raise CronError(f"bad range: {field}")
            start, end = int(a), int(b)
        elif part.isdigit():
            start = end = int(part)
        else:
            raise CronError(f"bad field: {field}")
        if start < low or end > high or start > end:
            raise CronError(f"field out of range: {field}")
        if start <= value <= end and (value - start) % step == 0:
            return True
    return False


def validate_cron(expr: str) -> tuple[str, str, str, str, str]:
    fields = (expr or "").split()
    if len(fields) != 5:
        raise CronError("cron expression must have 5 fields: minute hour day month weekday")
    _field_matches(fields[0], 0, 0, 59)
    _field_matches(fields[1], 0, 0, 23)
    _field_matches(fields[2], 1, 1, 31)
    _field_matches(fields[3], 1, 1, 12)
    _field_matches(fields[4], 0, 0, 7)
    return fields  # type: ignore[return-value]


def next_run(expr: str, tz_name: str, *, now: datetime | None = None) -> datetime:
    minute_f, hour_f, dom_f, month_f, dow_f = validate_cron(expr)
    tz = ZoneInfo(tz_name)
    now = (now or datetime.now(tz)).astimezone(tz).replace(second=0, microsecond=0)
    candidate = now + timedelta(minutes=1)
    for _ in range(60 * 24 * 40):
        dow_value = (candidate.weekday() + 1) % 7
        dow_ok = _field_matches(dow_f, dow_value, 0, 7) or (
            dow_value == 0 and _field_matches(dow_f, 7, 0, 7)
        )
        if (
            _field_matches(minute_f, candidate.minute, 0, 59)
            and _field_matches(hour_f, candidate.hour, 0, 23)
            and _field_matches(dom_f, candidate.day, 1, 31)
            and _field_matches(month_f, candidate.month, 1, 12)
            and dow_ok
        ):
            return candidate
        candidate += timedelta(minutes=1)
    raise CronError("no matching run time within 40 days")
