"""Workdays and timestamps. Pure: the caller supplies every time and zone."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, tzinfo


def workday(at: datetime, tz: tzinfo, boundary_hour: int) -> date:
    """The local workday ``at`` belongs to. Work after midnight but before the
    boundary hour still counts toward the previous day."""
    if at.tzinfo is None:
        raise ValueError("workday() needs an aware datetime")
    local = at.astimezone(tz)
    return (local - timedelta(hours=boundary_hour)).date()


def parse_instant(value: str) -> datetime:
    """Parse an ISO 8601 timestamp, treating a trailing Z as UTC."""
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def minute_floor(at: datetime) -> datetime:
    return at.astimezone(UTC).replace(second=0, microsecond=0)
