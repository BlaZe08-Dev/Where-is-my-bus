"""METHODOLOGY §3-4 formulas against hand calculations (acceptance 4) and ghost windows (acceptance 5)."""
import math

import pytest

from worker.db import read_df
from worker.metrics import avg_wait, ewt, label, reliability_index


def test_avg_wait_regular_service():
    # E[h^2]/(2E[h]) with h = 300 everywhere -> 90000 / 600 = 150 s (half the headway)
    assert avg_wait([300, 300, 300, 300]) == pytest.approx(150.0)


def test_avg_wait_and_ewt_hand_calc():
    # observed bunching: h = [60, 540, 60, 540]
    # E[h^2] = (3600 + 291600 + 3600 + 291600) / 4 = 147600 ; E[h] = 300
    # avg_wait = 147600 / 600 = 246 ; scheduled 300s -> 150 ; EWT = 96
    assert avg_wait([60, 540, 60, 540]) == pytest.approx(246.0)
    assert ewt([60, 540, 60, 540], [300] * 4) == pytest.approx(96.0)


def test_avg_wait_empty_is_nan():
    assert math.isnan(avg_wait([]))


@pytest.mark.parametrize(
    "ewt_s, sched, ghost, gap, expected",
    [
        (0, 600, 0.0, 30, 100.0),     # perfect
        (300, 600, 0.0, 30, 75.0),    # P_ewt = 50 * 0.5 = 25
        (600, 600, 0.5, 180, 0.0),    # all three penalties maxed: 50 + 30 + 20
        (1200, 600, 1.0, 999, 0.0),   # clipping: never below 0
        (-120, 600, 0.0, 10, 100.0),  # negative EWT and tiny gaps: no bonus above 100
        (60, 600, 0.1, 105, 79.0),    # 5 + 6 + 10 = 21 -> 79
    ],
)
def test_reliability_index_formula(ewt_s, sched, ghost, gap, expected):
    assert reliability_index(ewt_s, sched, ghost, gap) == pytest.approx(expected)


def test_reliability_index_missing_inputs_do_not_penalise():
    assert reliability_index(float("nan"), 600, float("nan"), float("nan")) == 100.0


@pytest.mark.parametrize("idx, lab", [(80, "Good"), (79.9, "Fair"), (60, "Fair"), (59.9, "Poor"), (None, None)])
def test_label_bands(idx, lab):
    assert label(idx) == lab


def test_ghost_windows(clean_db):
    """Two routes, trips every 15 min 06:00-10:00 (30 min long), fetches every minute 06:00-11:00.
    Route A has a bus pinging all along -> 0 ghost windows. Route B is silent 07:00-08:00 -> exactly the
    four windows 07:00, 07:15, 07:30, 07:45 are ghosts (scheduled_active >= 1, observed 0)."""
    from datetime import date

    from worker.metrics import build_ghost_windows
    from worker.timeutil import ts_at

    d = date(2026, 12, 16)  # Wednesday
    t0, mid = ts_at(d, 6 * 3600), ts_at(d, 0)
    with clean_db.cursor() as cur:
        cur.execute("INSERT INTO gtfs_calendar VALUES ('WK', 1, 1, 1, 1, 1, 0, 0, '20250101', '20301231')")
        for r in ("A", "B"):
            for k in range(17):
                dep = 6 * 3600 + 900 * k
                cur.execute("INSERT INTO gtfs_trips VALUES (%s, %s, 'WK', NULL, 0)", (f"{r}{k}", r))
                cur.execute("INSERT INTO gtfs_stop_times (trip_id, stop_sequence, stop_id, departure_s) "
                            "VALUES (%s, 1, 's1', %s), (%s, 2, 's2', %s)", (f"{r}{k}", dep, f"{r}{k}", dep + 1800))
        cur.execute("""INSERT INTO feed_fetches (fetched_at, feed_ts, n_entities, is_duplicate, http_status, source)
                       SELECT to_timestamp(t), to_timestamp(t), 2, false, 200, 'sim'
                       FROM generate_series(%s::bigint, %s::bigint, 60) t""", (t0, t0 + 5 * 3600))
        cur.execute("""INSERT INTO raw_pings (feed_ts, ping_ts, vehicle_id, route_id, lat, lon)
                       SELECT to_timestamp(t), to_timestamp(t), r || '1', r, 28.6, 77.2
                       FROM generate_series(%s::bigint, %s::bigint, 60) t, (VALUES ('A'), ('B')) v(r)
                       WHERE r = 'A' OR NOT (t >= %s AND t < %s)""",
                    (t0, t0 + int(4.5 * 3600), mid + 7 * 3600, mid + 8 * 3600))
    clean_db.commit()
    assert build_ghost_windows(clean_db) > 0
    g = read_df(clean_db, "SELECT route_id, EXTRACT(EPOCH FROM window_start)::bigint AS ws, is_ghost, "
                          "scheduled_active FROM ghost_windows")
    assert (g.scheduled_active >= 1).all()
    assert not g[g.route_id == "A"].is_ghost.any()
    ghosts = sorted(g[(g.route_id == "B") & g.is_ghost].ws - mid)
    assert ghosts == [7 * 3600, 7 * 3600 + 900, 7 * 3600 + 1800, 7 * 3600 + 2700]
