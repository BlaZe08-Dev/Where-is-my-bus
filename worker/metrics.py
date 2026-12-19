"""METHODOLOGY §3-4. The pure formulas below are implemented and are the spec in code; the builders are step 4."""
from __future__ import annotations

import time

import numpy as np
import pandas as pd
import psycopg

from worker.config import settings
from worker.db import copy_rows, read_df, truncate
from worker.timeutil import IST_OFFSET_S, day_type, hour_of_day_np, service_date, service_date_np


def avg_wait(headways_s) -> float:
    """Mean wait of a randomly arriving passenger: E[h^2] / (2 E[h]). Seconds."""
    h = np.asarray(headways_s, dtype=float)
    if h.size == 0 or h.mean() <= 0:
        return float("nan")
    return float((h ** 2).mean() / (2 * h.mean()))


def ewt(observed_s, scheduled_s) -> float:
    """Excess wait time = avg_wait(observed) - avg_wait(scheduled). May be negative."""
    return avg_wait(observed_s) - avg_wait(scheduled_s)


def _clip01(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def reliability_index(ewt_s: float, sched_headway_s: float, ghost_rate: float, ping_gap_p90_s: float) -> float:
    """METHODOLOGY §4, verbatim:
        P_ewt   = 50 * clip(ewt_s / sched_headway_s, 0, 1)
        P_ghost = 30 * clip(ghost_rate / 0.5, 0, 1)
        P_gap   = 20 * clip((ping_gap_p90_s - 30) / 150, 0, 1)
        index   = clip(100 - P_ewt - P_ghost - P_gap, 0, 100)
    NaN inputs count as 0 penalty for that term (missing data must not fake a bad score)."""
    def z(v: float) -> float:
        return 0.0 if v is None or np.isnan(v) else float(v)

    p_ewt = 50 * _clip01(z(ewt_s) / sched_headway_s) if sched_headway_s and sched_headway_s > 0 else 0.0
    p_ghost = 30 * _clip01(z(ghost_rate) / 0.5)
    p_gap = 20 * _clip01((z(ping_gap_p90_s) - 30) / 150) if not (ping_gap_p90_s is None or np.isnan(ping_gap_p90_s)) else 0.0
    return round(float(min(100.0, max(0.0, 100 - p_ewt - p_ghost - p_gap))), 1)


def label(index: float | None) -> str | None:
    """Good >= 80, Fair 60-79, Poor < 60."""
    if index is None or np.isnan(index):
        return None
    return "Good" if index >= 80 else "Fair" if index >= 60 else "Poor"


# ---------------------------------------------------------------- builders (step 4)

# Consecutive kept-ping gaps per vehicle (METHODOLOGY §3 "Ping gap p90"), gaps > 20 min ignored.
_PING_GAPS = """
    SELECT route_id, EXTRACT(EPOCH FROM ping_ts)::bigint AS t, gap FROM (
      SELECT route_id, ping_ts,
             EXTRACT(EPOCH FROM ping_ts - lag(ping_ts) OVER (PARTITION BY vehicle_id ORDER BY ping_ts))::float8 AS gap
      FROM raw_pings WHERE ping_ts IS NOT NULL AND vehicle_id IS NOT NULL) g
    WHERE gap > 0 AND gap <= %(max_gap)s"""


def _hour_start(ts) -> np.ndarray:
    """Unix seconds of the start of the IST clock hour containing ts."""
    ts = np.asarray(ts, dtype=np.int64)
    return (ts + IST_OFFSET_S) // 3600 * 3600 - IST_OFFSET_S


def _ingest(conn: psycopg.Connection, table: str, df: pd.DataFrame, ts_cols: tuple[str, ...] = ()) -> int:
    """COPY a DataFrame into a temp table, then INSERT ... SELECT with to_timestamp() on ts_cols."""
    cols = list(df.columns)
    with conn.cursor() as cur:
        cur.execute("DROP TABLE IF EXISTS stage_m")
        cur.execute(f"CREATE TEMP TABLE stage_m (LIKE {table}) ON COMMIT DROP")
        for c in ts_cols:
            cur.execute(f"ALTER TABLE stage_m ALTER COLUMN {c} TYPE FLOAT8 USING NULL")
    rows = (tuple(None if (isinstance(v, float) and np.isnan(v)) else v for v in r)
            for r in df.itertuples(index=False, name=None))
    copy_rows(conn, "stage_m", cols, rows)
    sel = ", ".join(f"to_timestamp({c})" if c in ts_cols else c for c in cols)
    with conn.cursor() as cur:
        cur.execute(f"INSERT INTO {table} ({', '.join(cols)}) SELECT {sel} FROM stage_m")
        return cur.rowcount


def build_ghost_windows(conn: psycopg.Connection) -> int:
    """METHODOLOGY §3 ghost windows. Only windows that the feed actually covered are written: a successful
    non-duplicate fetch inside the window, and the window ended before the last fetch (no future windows)."""
    truncate(conn, "ghost_windows")
    with conn.cursor() as cur:
        cur.execute("""
            WITH f AS (
              SELECT EXTRACT(EPOCH FROM fetched_at)::bigint AS ts FROM feed_fetches
              WHERE http_status = 200 AND NOT is_duplicate),
            days AS (
              SELECT d, EXTRACT(EPOCH FROM d::timestamp)::bigint - %(off)s AS mid,
                     CASE WHEN EXTRACT(ISODOW FROM d) >= 6 THEN 'weekend' ELSE 'weekday' END AS day_type
              FROM (SELECT DISTINCT (to_timestamp(ts + %(off)s) AT TIME ZONE 'UTC')::date AS d FROM f) x),
            trips AS (
              SELECT t.route_id, dt.day_type, min(st.departure_s) AS a, max(st.departure_s) AS b
              FROM gtfs_stop_times st JOIN gtfs_trips t USING (trip_id) JOIN gtfs_calendar c USING (service_id)
              CROSS JOIN LATERAL (VALUES
                ('weekday', greatest(c.monday, c.tuesday, c.wednesday, c.thursday, c.friday)),
                ('weekend', greatest(c.saturday, c.sunday))) AS dt(day_type, runs)
              WHERE dt.runs = 1 AND st.departure_s IS NOT NULL
              GROUP BY t.trip_id, t.route_id, dt.day_type),
            inst AS (
              SELECT s.route_id, dd.d, dd.mid + s.a AS a, dd.mid + s.b AS b
              FROM trips s JOIN days dd USING (day_type)),
            win AS (   -- trip active if first departure <= window end and last arrival >= window start
              SELECT route_id, ws, min(d) AS d, count(*) AS sched
              FROM inst, generate_series((a - 1) / %(w)s * %(w)s, b / %(w)s * %(w)s, %(w)s) AS ws
              GROUP BY 1, 2)
            INSERT INTO ghost_windows (route_id, window_start, service_date, scheduled_active,
                                       observed_vehicles, is_ghost)
            SELECT route_id, to_timestamp(ws), d, sched, obs, sched >= 1 AND obs = 0 FROM (
              SELECT w.*, (SELECT count(DISTINCT p.vehicle_id) FROM raw_pings p
                           WHERE p.route_id = w.route_id
                             AND p.ping_ts >= to_timestamp(w.ws) AND p.ping_ts < to_timestamp(w.ws + %(w)s)) AS obs
              FROM win w
              WHERE w.ws + %(w)s <= (SELECT max(ts) FROM f)
                AND EXISTS (SELECT 1 FROM feed_fetches ff
                            WHERE ff.fetched_at >= to_timestamp(w.ws) AND ff.fetched_at < to_timestamp(w.ws + %(w)s)
                              AND ff.http_status = 200 AND NOT ff.is_duplicate)) z""",
                    dict(off=IST_OFFSET_S, w=settings.GHOST_WINDOW_S))
        n = cur.rowcount
    conn.commit()
    return n


def _ghost_by_hour(conn: psycopg.Connection) -> pd.DataFrame:
    g = read_df(conn, "SELECT route_id, EXTRACT(EPOCH FROM window_start)::bigint AS ws, is_ghost FROM ghost_windows "
                      "WHERE scheduled_active >= 1")
    g["hour_start"] = _hour_start(g.ws.to_numpy())
    return g


def build_route_metrics(conn: psycopg.Connection) -> int:
    """route x IST hour: passages, headways, EWT (METHODOLOGY §3), ghost rate, ping gap p90, reliability index."""
    truncate(conn, "route_metrics")
    sp = read_df(conn, "SELECT route_id, EXTRACT(EPOCH FROM passed_at)::bigint AS t FROM stop_passages")
    hw = read_df(conn, "SELECT route_id, stop_id, EXTRACT(EPOCH FROM passed_at)::bigint AS t, headway_s::float8 AS h "
                       "FROM headways")
    sh = read_df(conn, "SELECT route_id, stop_id, day_type, dep_s, headway_s::float8 AS h FROM sched_headways")
    gaps = read_df(conn, _PING_GAPS, dict(max_gap=settings.PING_GAP_IGNORE_OVER_S))
    gh = _ghost_by_hour(conn)
    sp["hour_start"] = _hour_start(sp.t.to_numpy())
    hw["hour_start"] = _hour_start(hw.t.to_numpy())
    gaps["hour_start"] = _hour_start(gaps.t.to_numpy())
    sh["hour_of_day"] = (sh.dep_s // 3600) % 24

    keys = ["route_id", "hour_start"]
    m = pd.concat([sp[keys], gh[keys]]).drop_duplicates().reset_index(drop=True)
    if m.empty:
        conn.commit()
        return 0
    hs = m.hour_start.to_numpy()
    m["service_date"] = service_date_np(hs).astype(object)
    m["hour_of_day"] = hour_of_day_np(hs)
    m["day_type"] = [day_type(d) for d in m.service_date]

    # EWT per stop: avg_wait = E[h^2] / (2 E[h]) = sum(h^2) / (2 sum(h)), written with sums to stay vectorised
    obs = hw.assign(h2=hw.h ** 2).groupby(keys + ["stop_id"]).agg(n=("h", "size"), s1=("h", "sum"), s2=("h2", "sum"))
    obs = obs.reset_index().merge(m[keys + ["hour_of_day", "day_type"]], on=keys)
    sch = sh.assign(h2=sh.h ** 2).groupby(["route_id", "stop_id", "day_type", "hour_of_day"]).agg(
        ns=("h", "size"), ss1=("h", "sum"), ss2=("h2", "sum")).reset_index()
    e = obs.merge(sch, on=["route_id", "stop_id", "day_type", "hour_of_day"])
    e = e[(e.n >= 3) & (e.ns >= 2)]
    e = e.assign(ewt=e.s2 / (2 * e.s1) - e.ss2 / (2 * e.ss1), w=e.n.astype(float))
    e = e.assign(wx=e.ewt * e.w).groupby(keys).agg(wx=("wx", "sum"), w=("w", "sum"))
    ewt_rh = (e.wx / e.w).rename("ewt_s")

    agg = [
        sp.groupby(keys).size().rename("n_passages"),
        hw.groupby(keys).h.agg(["size", "mean"]).rename(columns={"size": "n_headways", "mean": "mean_headway_s"}),
        ewt_rh,
        gh.groupby(keys).is_ghost.mean().rename("ghost_rate"),
        gaps.groupby(keys).gap.quantile(0.9).rename("ping_gap_p90_s"),
    ]
    m = m.join(pd.concat(agg, axis=1), on=keys)
    sched_h = sh.groupby(["route_id", "day_type", "hour_of_day"]).h.mean().rename("sched_headway_s")
    m = m.join(sched_h, on=["route_id", "day_type", "hour_of_day"])
    m[["n_passages", "n_headways"]] = m[["n_passages", "n_headways"]].fillna(0).astype(int)
    m["reliability_index"] = [reliability_index(a, b, c, d) for a, b, c, d in zip(
        m.ewt_s, m.sched_headway_s, m.ghost_rate, m.ping_gap_p90_s, strict=True)]
    cols = ["route_id", "hour_start", "n_passages", "mean_headway_s", "ewt_s", "ghost_rate", "ping_gap_p90_s",
            "reliability_index", "n_headways", "sched_headway_s", "service_date", "hour_of_day", "day_type"]
    m["hour_start"] = m.hour_start.astype(float)
    m["hour_of_day"] = m.hour_of_day.astype(int)
    n = _ingest(conn, "route_metrics", m[cols], ts_cols=("hour_start",))
    conn.commit()
    return n


def build_route_summary(conn: psycopg.Connection) -> int:
    """One scorecard row per route over the whole data window (METHODOLOGY §3-4)."""
    truncate(conn, "route_summary")
    rm = read_df(conn, "SELECT route_id, EXTRACT(EPOCH FROM hour_start)::bigint AS hour_start, n_passages, "
                       "n_headways, ewt_s, sched_headway_s FROM route_metrics")
    if rm.empty:
        conn.commit()
        return 0
    hw = read_df(conn, "SELECT route_id, EXTRACT(EPOCH FROM passed_at)::bigint AS t, headway_s::float8 AS h "
                       "FROM headways")
    hw["hour_start"] = _hour_start(hw.t.to_numpy())
    hw = hw.merge(rm[["route_id", "hour_start", "sched_headway_s"]], on=["route_id", "hour_start"], how="left")
    gh = _ghost_by_hour(conn)
    other = read_df(conn, """
        SELECT r.route_id,
               (SELECT count(DISTINCT service_date) FROM stop_passages p
                WHERE p.route_id = r.route_id AND p.service_date < %(today)s) AS n_days,
               (SELECT count(*) FROM stop_passages p WHERE p.route_id = r.route_id) AS n_sp,
               (SELECT count(*) FROM passage_gaps g WHERE g.route_id = r.route_id) AS n_gaps
        FROM (SELECT DISTINCT route_id FROM route_metrics) r""",
                    dict(today=service_date(int(time.time())))).set_index("route_id")  # complete days only
    gap90 = read_df(conn, "SELECT route_id, percentile_cont(0.9) WITHIN GROUP (ORDER BY gap) AS ping_gap_p90_s "
                          "FROM (" + _PING_GAPS + ") x GROUP BY route_id",
                    dict(max_gap=settings.PING_GAP_IGNORE_OVER_S)).set_index("route_id")

    def wmean(g: pd.DataFrame, col: str) -> float:
        ok = g[col].notna() & (g.n_headways > 0)
        return float(np.average(g.loc[ok, col], weights=g.loc[ok, "n_headways"])) if ok.any() else float("nan")

    s = pd.DataFrame({
        "n_passages": rm.groupby("route_id").n_passages.sum(),
        "n_headways": rm.groupby("route_id").n_headways.sum(),
        "ewt_s": rm.groupby("route_id").apply(wmean, "ewt_s", include_groups=False),
        "sched_headway_s": rm.groupby("route_id").apply(wmean, "sched_headway_s", include_groups=False),
        "mean_headway_s": hw.groupby("route_id").h.mean(),
        "bunching_share": (hw.h < settings.BUNCHING_FRACTION * hw.sched_headway_s)
                          .where(hw.sched_headway_s.notna()).groupby(hw.route_id).mean(),
        "ghost_rate": gh.groupby("route_id").is_ghost.mean(),
    }).join(other).join(gap90)
    s = s[s.index.isin(other.index)]
    s["missing_passage_rate"] = s.n_gaps / (s.n_sp + s.n_gaps).where(lambda x: x > 0)
    s["reliability_index"] = [reliability_index(a, b, c, d) for a, b, c, d in zip(
        s.ewt_s, s.sched_headway_s, s.ghost_rate, s.ping_gap_p90_s.astype(float), strict=True)]
    s["last_updated"] = float(time.time())
    s = s.reset_index().rename(columns={"index": "route_id"})
    s[["n_passages", "n_headways", "n_days"]] = s[["n_passages", "n_headways", "n_days"]].fillna(0).astype(int)
    s["ping_gap_p90_s"] = s.ping_gap_p90_s.astype(float)
    cols = ["route_id", "n_passages", "n_headways", "n_days", "mean_headway_s", "sched_headway_s", "ewt_s",
            "ghost_rate", "ping_gap_p90_s", "bunching_share", "missing_passage_rate", "reliability_index",
            "last_updated"]
    n = _ingest(conn, "route_summary", s[cols], ts_cols=("last_updated",))
    conn.commit()
    return n


def build_feed_hourly(conn: psycopg.Connection) -> int:
    """Feed Health series per IST hour (METHODOLOGY §3): freshness, duplicate ratio, ping gap p90,
    missing trip rate, stale and invalid share."""
    truncate(conn, "feed_hourly")
    with conn.cursor() as cur:
        cur.execute("""
            WITH ff AS (
              SELECT *, to_timestamp((EXTRACT(EPOCH FROM fetched_at)::bigint + %(off)s) / 3600 * 3600 - %(off)s) AS hs
              FROM feed_fetches),
            pg AS (
              SELECT to_timestamp((t + %(off)s) / 3600 * 3600 - %(off)s) AS hs,
                     percentile_cont(0.9) WITHIN GROUP (ORDER BY gap) AS p90
              FROM (""" + _PING_GAPS + """) g GROUP BY 1)
            INSERT INTO feed_hourly (hour_start, n_fetches, n_duplicate, duplicate_ratio, freshness_median_s,
                                     ping_gap_p90_s, missing_trip_rate, stale_share, invalid_share,
                                     n_kept, n_stale, n_invalid, n_dup_ping)
            SELECT ff.hs, count(*), count(*) FILTER (WHERE is_duplicate),
                   avg(is_duplicate::int),
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM fetched_at - feed_ts))
                     FILTER (WHERE NOT is_duplicate AND feed_ts IS NOT NULL),
                   max(pg.p90),
                   sum(n_missing_trip)::float8 / NULLIF(sum(n_kept), 0),
                   sum(n_stale) FILTER (WHERE NOT is_duplicate)::float8
                     / NULLIF(sum(n_entities) FILTER (WHERE NOT is_duplicate), 0),
                   sum(n_invalid) FILTER (WHERE NOT is_duplicate)::float8
                     / NULLIF(sum(n_entities) FILTER (WHERE NOT is_duplicate), 0),
                   sum(n_kept), sum(n_stale), sum(n_invalid), sum(n_dup_ping)
            FROM ff LEFT JOIN pg USING (hs)
            GROUP BY ff.hs""", dict(off=IST_OFFSET_S, max_gap=settings.PING_GAP_IGNORE_OVER_S))
        n = cur.rowcount
    conn.commit()
    return n
