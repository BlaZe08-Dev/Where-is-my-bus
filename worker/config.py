"""Every constant and environment variable in one place (CLAUDE.md hard rule: no inline thresholds)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


@dataclass(frozen=True)
class Settings:
    # --- infrastructure
    DATABASE_URL: str = field(default_factory=lambda: _env("DATABASE_URL", "postgresql://bustruth:bustruth@localhost:5432/bustruth"))
    TEST_DATABASE_URL: str = field(default_factory=lambda: _env("TEST_DATABASE_URL", "postgresql://bustruth:bustruth@localhost:5432/bustruth_test"))
    DATA_DIR: str = field(default_factory=lambda: _env("DATA_DIR", "data"))

    # --- mode
    DATA_MODE: str = field(default_factory=lambda: _env("DATA_MODE", "simulated"))  # simulated | live

    # --- city block (multi-city would start here; ship one city)
    CITY_NAME: str = "Delhi (synthetic network)"
    CITY_TZ: str = "Asia/Kolkata"
    CITY_CENTER: tuple[float, float] = (28.6139, 77.2090)                    # lat, lon
    CITY_BBOX: tuple[float, float, float, float] = (28.45, 76.95, 28.80, 77.35)  # min_lat, min_lon, max_lat, max_lon

    # --- simulator (docs/SIMULATOR.md)
    SIM_URL: str = field(default_factory=lambda: _env("SIM_URL", "http://localhost:8090"))
    SIM_SEED: int = field(default_factory=lambda: _int("SIM_SEED", 42))
    SIM_ROUTES: int = 12
    SIM_BACKFILL_DAYS: int = field(default_factory=lambda: _int("SIM_BACKFILL_DAYS", 7))
    SIM_SERVICE_START: str = field(default_factory=lambda: _env("SIM_SERVICE_START", "05:00"))
    SIM_SERVICE_END: str = field(default_factory=lambda: _env("SIM_SERVICE_END", "24:00"))
    SIM_PING_EVERY_S: int = 10
    SIM_GPS_NOISE_M: float = 12.0

    # --- live OTD (step 8)
    OTD_BASE_URL: str = field(default_factory=lambda: _env("OTD_BASE_URL", "https://otd.delhi.gov.in"))
    OTD_KEY: str = field(default_factory=lambda: _env("OTD_KEY", ""), repr=False)
    OTD_STATIC_GTFS_URL: str = field(default_factory=lambda: _env("OTD_STATIC_GTFS_URL", ""))
    OTD_STATIC_GTFS_PATH: str = field(default_factory=lambda: _env("OTD_STATIC_GTFS_PATH", ""))

    # --- Geniffy "My commute" (step 9). Empty = feature off. Never log it.
    GENIFFY_API_KEY: str = field(default_factory=lambda: _env("GENIFFY_API_KEY", ""), repr=False)

    # --- poller (METHODOLOGY §1)
    POLL_INTERVAL_S: int = field(default_factory=lambda: _int("POLL_INTERVAL_S", 30))
    FETCH_TIMEOUT_S: int = 15
    STALE_S: int = 120
    RAW_RETENTION_DAYS: int = field(default_factory=lambda: _int("RAW_RETENTION_DAYS", 7))

    # --- processor (METHODOLOGY §2-3)
    PROCESS_INTERVAL_S: int = field(default_factory=lambda: _int("PROCESS_INTERVAL_S", 600))
    OFFROUTE_M: float = 150.0
    PASSAGE_MAX_GAP_S: int = 120
    MIN_HEADWAY_S: int = 10
    RUN_SPLIT_GAP_S: int = 20 * 60
    PING_GAP_IGNORE_OVER_S: int = 20 * 60
    GHOST_WINDOW_S: int = 900
    MIN_SCORE_HEADWAYS: int = 30
    BUNCHING_FRACTION: float = 0.5

    # --- ETA + back-test (METHODOLOGY §5-6)
    MIN_SEGMENT_N: int = 20
    ETA_RESAMPLES: int = 500
    ETA_MAX_VEHICLE_AGE_S: int = 300
    PASSED_STOP_M: float = 30.0          # a bus this close to the stop counts as past it
    BACKTEST_HORIZONS_MIN: tuple[int, ...] = (5, 10, 15)
    BACKTEST_MAX_ARRIVALS: int = 4000
    TARGET_COVERAGE: float = 0.80


settings = Settings()
