from datetime import date

import numpy as np

from worker.timeutil import (
    day_type,
    gtfs_time_to_s,
    hhmm_to_s,
    hour_of_day,
    hour_of_day_np,
    ist_iso,
    service_date,
    service_date_np,
    ts_at,
)


def test_ist_midnight_edges():
    d = date(2026, 12, 18)
    midnight = ts_at(d, 0)                      # 2026-12-17T18:30:00Z
    assert service_date(midnight) == d
    assert service_date(midnight - 1) == date(2026, 12, 17)
    assert hour_of_day(midnight) == 0
    assert hour_of_day(midnight - 1) == 23
    assert ist_iso(midnight) == "2026-12-18T00:00:00+05:30"


def test_vectorised_matches_scalar():
    base = ts_at(date(2026, 12, 18), 0)
    ts = np.array([base - 1, base, base + 3600 * 13 + 59, base + 86399])
    assert list(hour_of_day_np(ts)) == [hour_of_day(int(t)) for t in ts]
    assert [str(x) for x in service_date_np(ts)] == [str(service_date(int(t))) for t in ts]


def test_gtfs_times_past_midnight():
    assert gtfs_time_to_s("25:10:00") == 90600
    assert hhmm_to_s("24:00") == 86400


def test_day_type():
    assert day_type(date(2026, 12, 19)) == "weekend"   # Saturday
    assert day_type(date(2026, 12, 18)) == "weekday"   # Friday
