-- BusTruth schema — PostgreSQL 16 + PostGIS 3.
-- Tables raw_pings, feed_fetches, stop_passages, route_metrics, segment_times follow the developer
-- brief §5 column-for-column; extra columns/tables are marked "-- ext" and documented in docs/DATA_MODEL.md.
-- Applied by worker/db.py::init_schema() (idempotent). Mounted into the db container's
-- /docker-entrypoint-initdb.d as 001_schema.sql so a fresh volume starts ready.
--
-- Conventions: timestamps are TIMESTAMPTZ (stored UTC). service_date is the Asia/Kolkata calendar date.
-- day_type is 'weekday' | 'weekend'. Empty trip_id is stored as NULL, never ''.

CREATE EXTENSION IF NOT EXISTS postgis;

-- ============================================================ run metadata (ext)
CREATE TABLE IF NOT EXISTS meta (
  key   TEXT PRIMARY KEY,   -- data_mode, sim_seed, first_service_date, holdout_date, city_name, built_at
  value TEXT NOT NULL
);

-- ============================================================ static GTFS, loaded as-is with gtfs_ prefix
CREATE TABLE IF NOT EXISTS gtfs_routes (
  route_id TEXT PRIMARY KEY, agency_id TEXT, route_short_name TEXT, route_long_name TEXT, route_type INT
);
CREATE TABLE IF NOT EXISTS gtfs_stops (
  stop_id TEXT PRIMARY KEY, stop_name TEXT, stop_lat DOUBLE PRECISION, stop_lon DOUBLE PRECISION,
  geom GEOGRAPHY(Point, 4326)
);
CREATE TABLE IF NOT EXISTS gtfs_trips (
  trip_id TEXT PRIMARY KEY, route_id TEXT, service_id TEXT, shape_id TEXT, direction_id INT
);
CREATE TABLE IF NOT EXISTS gtfs_stop_times (
  trip_id TEXT, stop_sequence INT, stop_id TEXT,
  arrival_time TEXT, departure_time TEXT,     -- raw 'HH:MM:SS', may exceed 24:00:00
  departure_s INT,                            -- ext: seconds after service-day midnight
  PRIMARY KEY (trip_id, stop_sequence)
);
CREATE TABLE IF NOT EXISTS gtfs_shapes (
  shape_id TEXT, shape_pt_sequence INT, shape_pt_lat DOUBLE PRECISION, shape_pt_lon DOUBLE PRECISION,
  PRIMARY KEY (shape_id, shape_pt_sequence)
);
CREATE TABLE IF NOT EXISTS gtfs_calendar (
  service_id TEXT PRIMARY KEY,
  monday INT, tuesday INT, wednesday INT, thursday INT, friday INT, saturday INT, sunday INT,
  start_date TEXT, end_date TEXT
);

-- ============================================================ static, derived (ext) — static_loader.py
CREATE TABLE IF NOT EXISTS route_shapes (
  route_id TEXT PRIMARY KEY, shape_id TEXT NOT NULL, length_m DOUBLE PRECISION NOT NULL,
  geom GEOGRAPHY(LineString, 4326)
);
CREATE TABLE IF NOT EXISTS route_stops (      -- stop order + distance along the route shape
  route_id TEXT, stop_sequence INT, stop_id TEXT, dist_m DOUBLE PRECISION,
  PRIMARY KEY (route_id, stop_sequence)
);
CREATE INDEX IF NOT EXISTS ix_route_stops_stop ON route_stops (stop_id);

CREATE TABLE IF NOT EXISTS sched_headways (   -- scheduled gaps at each stop; used ONLY for EWT baseline + ghost expectation
  route_id TEXT, stop_id TEXT, day_type TEXT,
  dep_s INT,                                  -- seconds after midnight of the later departure
  headway_s INT,
  PRIMARY KEY (route_id, stop_id, day_type, dep_s)
);

-- ============================================================ raw data (written by poller) — brief §5
CREATE TABLE IF NOT EXISTS raw_pings (
  id          BIGSERIAL PRIMARY KEY,
  feed_ts     TIMESTAMPTZ NOT NULL,           -- feed header timestamp
  ping_ts     TIMESTAMPTZ,                    -- vehicle timestamp
  vehicle_id  TEXT,
  trip_id     TEXT,
  route_id    TEXT,
  lat         DOUBLE PRECISION,
  lon         DOUBLE PRECISION,
  geom        GEOGRAPHY(Point, 4326),
  received_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_raw_pings_route_ts ON raw_pings (route_id, ping_ts);
CREATE INDEX IF NOT EXISTS ix_raw_pings_trip_ts  ON raw_pings (trip_id, ping_ts);
-- ext: repeated identical (vehicle, ping_ts) pairs are dropped via ON CONFLICT DO NOTHING
CREATE UNIQUE INDEX IF NOT EXISTS ux_raw_pings_vehicle_ts ON raw_pings (vehicle_id, ping_ts);

-- feed-level health (one row per fetch) — brief §5 + ext drop counters
CREATE TABLE IF NOT EXISTS feed_fetches (
  fetched_at     TIMESTAMPTZ PRIMARY KEY,
  feed_ts        TIMESTAMPTZ,
  n_entities     INT,
  is_duplicate   BOOLEAN,                     -- same feed_ts as previous fetch
  http_status    INT,
  latency_ms     INT,
  source         TEXT,                        -- ext: 'sim' | 'otd'
  n_kept         INT DEFAULT 0,               -- ext
  n_stale        INT DEFAULT 0,               -- ext: feed_ts - ping_ts > STALE_S
  n_invalid      INT DEFAULT 0,               -- ext: zero / out-of-city coords, no vehicle id
  n_dup_ping     INT DEFAULT 0,               -- ext: (vehicle_id, ping_ts) already stored
  n_missing_trip INT DEFAULT 0                -- ext: kept pings with NULL trip_id
);

-- ============================================================ processor
CREATE TABLE IF NOT EXISTS trip_pings (       -- ext: pings snapped to the route shape
  trip_key     TEXT,                          -- trip_id, or 'route:vehicle:run' fallback
  route_id     TEXT NOT NULL,
  vehicle_id   TEXT NOT NULL,
  ping_ts      TIMESTAMPTZ NOT NULL,
  dist_m       DOUBLE PRECISION NOT NULL,     -- monotone distance along shape
  offroute_m   DOUBLE PRECISION NOT NULL,
  service_date DATE NOT NULL,
  PRIMARY KEY (trip_key, ping_ts)
);
CREATE INDEX IF NOT EXISTS ix_trip_pings_route_ts ON trip_pings (route_id, ping_ts);

-- derived: when a vehicle passed a stop — brief §5 + ext
CREATE TABLE IF NOT EXISTS stop_passages (
  trip_id TEXT, vehicle_id TEXT, stop_id TEXT,  -- trip_id holds the trip_key (may be a fallback key)
  route_id TEXT, passed_at TIMESTAMPTZ,
  method TEXT,                                  -- 'interpolated' | 'nearest'
  stop_sequence INT,                            -- ext
  service_date DATE,                            -- ext
  hour_of_day INT,                              -- ext: IST hour
  day_type TEXT,                                -- ext
  PRIMARY KEY (trip_id, vehicle_id, stop_id, passed_at)
);
CREATE INDEX IF NOT EXISTS ix_passages_route_stop_ts ON stop_passages (route_id, stop_id, passed_at);

CREATE TABLE IF NOT EXISTS passage_gaps (      -- ext: stops skipped (bracketing pings > PASSAGE_MAX_GAP_S apart)
  trip_id TEXT, route_id TEXT, stop_id TEXT, stop_sequence INT, gap_s INT,
  service_date DATE,                           -- GTFS trip_ids repeat daily; the date keeps each day's gap
  PRIMARY KEY (trip_id, service_date, stop_sequence)
);

CREATE TABLE IF NOT EXISTS headways (          -- ext: observed gap to the previous bus at a stop, same service day
  route_id TEXT, stop_id TEXT, passed_at TIMESTAMPTZ,
  headway_s INT, service_date DATE, hour_of_day INT, day_type TEXT,
  PRIMARY KEY (route_id, stop_id, passed_at)
);

-- ============================================================ metrics
CREATE TABLE IF NOT EXISTS ghost_windows (     -- ext
  route_id TEXT, window_start TIMESTAMPTZ, service_date DATE,
  scheduled_active INT, observed_vehicles INT, is_ghost BOOLEAN,
  PRIMARY KEY (route_id, window_start)
);

-- derived: metrics per route per hour — brief §5 + ext
CREATE TABLE IF NOT EXISTS route_metrics (
  route_id TEXT, hour_start TIMESTAMPTZ,
  n_passages INT, mean_headway_s DOUBLE PRECISION,
  ewt_s DOUBLE PRECISION,                       -- excess wait time
  ghost_rate DOUBLE PRECISION,
  ping_gap_p90_s DOUBLE PRECISION,
  reliability_index DOUBLE PRECISION,           -- 0-100, METHODOLOGY §4
  n_headways INT,                               -- ext
  sched_headway_s DOUBLE PRECISION,             -- ext
  service_date DATE, hour_of_day INT, day_type TEXT,  -- ext
  PRIMARY KEY (route_id, hour_start)
);

CREATE TABLE IF NOT EXISTS route_summary (     -- ext: whole data window, one row per route (scorecards)
  route_id TEXT PRIMARY KEY,
  n_passages INT, n_headways INT, n_days INT,
  mean_headway_s DOUBLE PRECISION, sched_headway_s DOUBLE PRECISION,
  ewt_s DOUBLE PRECISION, ghost_rate DOUBLE PRECISION, ping_gap_p90_s DOUBLE PRECISION,
  bunching_share DOUBLE PRECISION, missing_passage_rate DOUBLE PRECISION,
  reliability_index DOUBLE PRECISION,
  last_updated TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS feed_hourly (       -- ext: Feed Health time series
  hour_start TIMESTAMPTZ PRIMARY KEY,
  n_fetches INT, n_duplicate INT, duplicate_ratio DOUBLE PRECISION,
  freshness_median_s DOUBLE PRECISION, ping_gap_p90_s DOUBLE PRECISION,
  missing_trip_rate DOUBLE PRECISION, stale_share DOUBLE PRECISION, invalid_share DOUBLE PRECISION,
  n_kept INT, n_stale INT, n_invalid INT, n_dup_ping INT
);

-- ============================================================ ETA
CREATE TABLE IF NOT EXISTS segment_obs (       -- ext: one observed consecutive-stop traversal (resampling pool)
  route_id TEXT, from_seq INT, from_stop TEXT, to_stop TEXT,
  service_date DATE, hour_of_day INT, day_type TEXT,
  travel_s DOUBLE PRECISION, trip_id TEXT
);
CREATE INDEX IF NOT EXISTS ix_segobs ON segment_obs (route_id, from_seq, hour_of_day, day_type);

-- derived: segment travel times for ETA ranges — brief §5 (+ PK)
CREATE TABLE IF NOT EXISTS segment_times (
  route_id TEXT, from_stop TEXT, to_stop TEXT,
  hour_of_day INT, day_type TEXT,               -- 'weekday' | 'weekend'
  n INT, p10 DOUBLE PRECISION, p50 DOUBLE PRECISION, p90 DOUBLE PRECISION,
  PRIMARY KEY (route_id, from_stop, to_stop, hour_of_day, day_type)
);

CREATE TABLE IF NOT EXISTS route_pace (        -- ext: seconds per metre; ETA fallback. hour_of_day = -1 means all-day
  route_id TEXT, hour_of_day INT, day_type TEXT,
  n INT, p10 DOUBLE PRECISION, p50 DOUBLE PRECISION, p90 DOUBLE PRECISION,
  PRIMARY KEY (route_id, hour_of_day, day_type)
);

-- ============================================================ back-test (ext)
CREATE TABLE IF NOT EXISTS backtest_results (
  id BIGSERIAL PRIMARY KEY,
  route_id TEXT, stop_id TEXT, trip_id TEXT,
  horizon_min INT,                              -- 5 | 10 | 15
  predicted_at TIMESTAMPTZ,
  actual_s DOUBLE PRECISION,
  p10_s DOUBLE PRECISION, p50_s DOUBLE PRECISION, p90_s DOUBLE PRECISION,
  baseline_s DOUBLE PRECISION,
  covered BOOLEAN,
  fallback_level INT                            -- 0 segment-hour, 1 route-hour pace, 2 route all-day pace
);

CREATE TABLE IF NOT EXISTS backtest_summary (
  horizon_min INT PRIMARY KEY,                  -- 0 = all horizons pooled
  n INT, mae_s DOUBLE PRECISION, baseline_mae_s DOUBLE PRECISION,
  coverage DOUBLE PRECISION, median_width_s DOUBLE PRECISION,
  holdout_date DATE
);
