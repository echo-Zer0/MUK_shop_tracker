"""UTC timestamp and configured-timezone formatting/calculation helpers."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


def utc_now() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def to_utc_iso(dt: datetime) -> str:
    """Format a datetime as UTC ISO-8601 text ending with Z."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_now_iso() -> str:
    """Return the current UTC time formatted as ISO-8601 text."""
    return to_utc_iso(utc_now())


def parse_utc_iso(value: str) -> datetime:
    """Parse an ISO-8601 timestamp string and normalize it to aware UTC."""
    if not value or not isinstance(value, str):
        raise ValueError("Empty timestamp")
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt


def to_local_dt(iso_str: str, tz_name: str) -> datetime:
    """Convert a UTC ISO-8601 string to a timezone-aware local datetime."""
    dt_utc = parse_utc_iso(iso_str)
    return dt_utc.astimezone(ZoneInfo(tz_name))


def format_local(iso_str: str | None, tz_name: str, fmt: str = "%d-%m-%Y %I:%M %p") -> str:
    """Format a UTC ISO-8601 string in the configured timezone."""
    if not iso_str:
        return ""
    return to_local_dt(iso_str, tz_name).strftime(fmt)


def local_date_str(iso_str: str, tz_name: str) -> str:
    """Return DD-MM-YYYY in the configured timezone."""
    return to_local_dt(iso_str, tz_name).strftime("%d-%m-%Y")


def local_time_str(iso_str: str, tz_name: str) -> str:
    """Return 12-hour HH:MM:SS AM/PM in the configured timezone."""
    return to_local_dt(iso_str, tz_name).strftime("%I:%M:%S %p")


def local_day_of_week(iso_str: str, tz_name: str) -> str:
    """Return the English weekday name in the configured timezone."""
    return to_local_dt(iso_str, tz_name).strftime("%A")


def day_bounds_utc(tz_name: str, ref_utc: datetime | None = None) -> tuple[str, str]:
    """Return [start_utc_iso, end_utc_iso) for the current local calendar day."""
    tz = ZoneInfo(tz_name)
    now_local = (ref_utc or utc_now()).astimezone(tz)
    start_local = datetime.combine(now_local.date(), time.min, tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    return to_utc_iso(start_local), to_utc_iso(end_local)


def week_bounds_utc(tz_name: str, ref_utc: datetime | None = None) -> tuple[str, str]:
    """Return [monday_00_utc_iso, next_monday_00_utc_iso) in the configured timezone."""
    tz = ZoneInfo(tz_name)
    now_local = (ref_utc or utc_now()).astimezone(tz)
    monday_date = now_local.date() - timedelta(days=now_local.weekday())
    start_local = datetime.combine(monday_date, time.min, tzinfo=tz)
    end_local = start_local + timedelta(days=7)
    return to_utc_iso(start_local), to_utc_iso(end_local)


def month_bounds_utc(tz_name: str, ref_utc: datetime | None = None) -> tuple[str, str]:
    """Return [first_of_month_00_utc_iso, first_of_next_month_00_utc_iso) in the configured timezone."""
    tz = ZoneInfo(tz_name)
    now_local = (ref_utc or utc_now()).astimezone(tz)
    first_of_month = now_local.date().replace(day=1)
    if first_of_month.month == 12:
        next_month = first_of_month.replace(year=first_of_month.year + 1, month=1)
    else:
        next_month = first_of_month.replace(month=first_of_month.month + 1)
    start_local = datetime.combine(first_of_month, time.min, tzinfo=tz)
    end_local = datetime.combine(next_month, time.min, tzinfo=tz)
    return to_utc_iso(start_local), to_utc_iso(end_local)


def local_date_range_to_utc(
    start_date_str: str | None, end_date_str: str | None, tz_name: str
) -> tuple[str | None, str | None]:
    """Convert optional YYYY-MM-DD local date filters into UTC ISO bounds [start, end)."""
    tz = ZoneInfo(tz_name)
    start_iso = None
    end_iso = None
    if start_date_str:
        d_start = date.fromisoformat(start_date_str)
        start_local = datetime.combine(d_start, time.min, tzinfo=tz)
        start_iso = to_utc_iso(start_local)
    if end_date_str:
        d_end = date.fromisoformat(end_date_str) + timedelta(days=1)
        end_local = datetime.combine(d_end, time.min, tzinfo=tz)
        end_iso = to_utc_iso(end_local)
    return start_iso, end_iso
