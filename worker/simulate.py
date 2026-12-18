"""Synthetic Delhi-style network + faulty GTFS-RT feed. Spec: docs/SIMULATOR.md (step 2; backfill in step 3).

CLI:
    python -m worker.simulate gtfs --out data
    python -m worker.simulate serve --port 8090
    python -m worker.simulate backfill --days 7
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from worker.feed_source import FetchResult

PROFILES = {  # SIMULATOR.md §2: round-robin good, fair, poor
    "good": dict(dispatch_sigma_s=30, bunch_share=0.0, bunch_shift=0.0, cancel_share=0.0, outages=(0, 0),
                 ping_gap_chance=0.03, speed_kmh=(20, 22)),
    "fair": dict(dispatch_sigma_s=120, bunch_share=0.05, bunch_shift=0.5, cancel_share=0.03, outages=(0, 0),
                 ping_gap_chance=0.08, speed_kmh=(16, 19)),
    "poor": dict(dispatch_sigma_s=240, bunch_share=0.15, bunch_shift=0.6, cancel_share=0.06, outages=(1, 2),
                 ping_gap_chance=0.20, speed_kmh=(13, 16)),
}
HOUR_FACTOR = {**{h: 0.85 for h in (0, 1, 2, 3, 4, 5, 6, 7)}, **{h: 1.45 for h in (8, 9, 10)},
               **{h: 1.10 for h in range(11, 17)}, **{h: 1.55 for h in range(17, 21)},
               **{h: 0.95 for h in (21, 22, 23)}}
WEEKDAY_HEADWAYS_MIN = (6, 8, 10, 12, 15)
SCHEDULE_SPEED_KMH = 18.0   # constant-speed timetable, reproducing the OTD caveat


@dataclass
class Network:
    routes: pd.DataFrame
    stops: pd.DataFrame
    trips: pd.DataFrame
    stop_times: pd.DataFrame
    shapes: pd.DataFrame
    calendar: pd.DataFrame
    profiles: dict[str, str]            # route_id -> good | fair | poor
    headway_min: dict[str, int] = field(default_factory=dict)


@dataclass
class TripPlan:
    trip_id: str
    route_id: str
    vehicle_id: str
    send_trip_id: bool
    t: np.ndarray        # int64 unix seconds, one per 10 s ping (after gaps are cut out)
    lat: np.ndarray
    lon: np.ndarray


@dataclass
class DayPlan:
    service_date: date
    trips: list[TripPlan]
    duplicate_prob: np.ndarray          # per poll-minute probability of serving the previous snapshot
    lag_s: np.ndarray                   # per poll-minute feed lag
    truth: pd.DataFrame                 # trip_id, vehicle_id, stop_id, stop_sequence, true_arrival_ts


def build_network(seed: int) -> Network:
    """SIMULATOR.md §1-2. Deterministic from `seed`."""
    raise NotImplementedError("step 2")


def write_gtfs(net: Network, out_dir: Path) -> Path:
    """Write agency/routes/stops/trips/stop_times/shapes/calendar .txt files and a zip. Returns the zip path."""
    raise NotImplementedError("step 2")


def build_day_plan(net: Network, d: date, seed: int) -> DayPlan:
    """SIMULATOR.md §3-4 for one service date. rng = default_rng([seed, yyyymmdd])."""
    raise NotImplementedError("step 2")


def snapshot(plan: DayPlan, at_ts: int, rng: np.random.Generator) -> bytes:
    """Serialised FeedMessage (VehiclePositions) as the feed would look at `at_ts`, with faults applied."""
    raise NotImplementedError("step 2")


class SimFeedSource:
    """FeedSource backed by the simulator. Used in-process by backfill and by the HTTP server."""

    source = "sim"

    def __init__(self, net: Network, seed: int):
        self.net = net
        self.seed = seed

    def poll_times(self, d: date) -> list[int]:
        """Unix seconds every POLL_INTERVAL_S across the service day `d`."""
        raise NotImplementedError("step 2")

    def fetch(self, at_ts: int | None = None) -> FetchResult:
        """at_ts=None means wall-clock now. Duplicate snapshots return the previous bytes exactly."""
        raise NotImplementedError("step 2")


def serve(port: int) -> None:
    """HTTP: /api/realtime/VehiclePositions.pb, /gtfs/static.zip, /health (SIMULATOR.md §5).

    Step 1: /health only, so the `sim` service stays up. Step 2 adds the feed and static zip.
    """
    import json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.split("?")[0] == "/health":
                body, status = json.dumps({"ok": True}).encode(), 200
            else:
                body, status = b'{"error": "not found"}', 404
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    print(f"sim listening on :{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


def backfill(days: int) -> None:
    """Previous `days` dates through poller.ingest_fetch in-process; sets meta (SIMULATOR.md §5)."""
    raise NotImplementedError("step 3")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="worker.simulate")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gtfs")
    g.add_argument("--out", default="data")
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8090)
    b = sub.add_parser("backfill")
    b.add_argument("--days", type=int, default=None)
    args = p.parse_args(argv)

    from worker.config import settings
    if args.cmd == "gtfs":
        print(write_gtfs(build_network(settings.SIM_SEED), Path(args.out)))
    elif args.cmd == "serve":
        serve(args.port)
    elif args.cmd == "backfill":
        backfill(args.days or settings.SIM_BACKFILL_DAYS)


if __name__ == "__main__":
    main()
