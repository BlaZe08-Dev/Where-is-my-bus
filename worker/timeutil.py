"""The only IST-aware module (DECISIONS D4). Numeric times elsewhere are int unix seconds (UTC)."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

from worker.config import settings

IST = ZoneInfo(settings.CITY_TZ)
IST_OFFSET_S = 5 * 3600 + 30 * 60  # Asia/Kolkata has no DST


def service_date(ts: int) -> date:
    """IST calendar date of a unix timestamp."""
    return datetime.fromtimestamp(ts, IST).date()


def hour_of_day(ts: int) -> int:
    """IST hour (0-23) of a unix timestamp."""
    return datetime.fromtimestamp(ts, IST).hour


def hour_of_day_np(ts: np.ndarray) -> np.ndarray:
    """Vectorised IST hour for int64 arrays."""
    return ((np.asarray(ts, dtype=np.int64) + IST_OFFSET_S) // 3600) % 24


def service_date_np(ts: np.ndarray) -> np.ndarray:
    """Vectorised IST date as numpy datetime64[D]."""
    days = (np.asarray(ts, dtype=np.int64) + IST_OFFSET_S) // 86400
    return days.astype("datetime64[D]")


def day_type(d: date) -> str:
    return "weekend" if d.weekday() >= 5 else "weekday"


def ts_at(d: date, secs_after_midnight: int) -> int:
    """Unix seconds for IST midnight of `d` plus an offset (may exceed 86400 for GTFS times past 24:00)."""
    midnight = datetime(d.year, d.month, d.day, tzinfo=IST)
    return int(midnight.timestamp()) + int(secs_after_midnight)


def ist_iso(ts: int | float | None) -> str | None:
    """ISO-8601 string in IST, e.g. 2026-12-18T21:26:00+05:30 (the API's timestamp format)."""
    if ts is None:
        return None
    return datetime.fromtimestamp(int(ts), IST).isoformat()


def gtfs_time_to_s(hhmmss: str) -> int:
    """'25:10:00' -> 90600. GTFS times may exceed 24:00."""
    h, m, s = (int(x) for x in hhmmss.strip().split(":"))
    return h * 3600 + m * 60 + s


def hhmm_to_s(hhmm: str) -> int:
    """'05:00' -> 18000, '24:00' -> 86400."""
    h, m = (int(x) for x in hhmm.split(":"))
    return h * 3600 + m * 60


def now_utc() -> datetime:
    return datetime.now(UTC)


def previous_dates(today: date, n: int) -> list[date]:
    """The n dates before `today`, oldest first."""
    return [today - timedelta(days=i) for i in range(n, 0, -1)]
