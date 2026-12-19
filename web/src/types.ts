// Mirrors docs/API.md and api/schemas.py exactly. Change all three together.

export type Label = "Good" | "Fair" | "Poor";
export type Confidence = "high" | "medium" | "low";
export type Status = "ok" | "warn" | "bad";

export interface Meta {
  data_mode: "simulated" | "live";
  feed_source: "sim" | "otd";
  city_name: string;
  now: string;
  first_service_date: string | null;
  holdout_date: string | null;
  n_routes: number;
  built_at: string | null;
  map_center: [number, number]; // [lat, lon]
}

export interface RouteScore {
  route_id: string;
  short_name: string;
  long_name: string;
  reliability_index: number | null;
  label: Label | null;
  low_sample: boolean;
  ewt_s: number | null;
  ghost_rate: number | null;
  ping_gap_p90_s: number | null;
  bunching_share: number | null;
  sched_headway_s: number | null;
  mean_headway_s: number | null;
  n_headways: number;
  n_passages: number;
  n_days: number;
  last_updated: string | null;
}

export interface RoutesResponse {
  generated_at: string;
  routes: RouteScore[];
}

export type RouteSort = "reliability_index" | "ewt_s" | "ghost_rate" | "route_id";

export interface StopOnRoute { stop_id: string; name: string; sequence: number; lat: number; lon: number; dist_m: number; }
export interface LiveVehicle { vehicle_id: string; trip_key: string; lat: number; lon: number; last_ping: string; last_ping_age_s: number; }
export interface HistBin { start_s: number; count: number; }

export interface RouteDetail {
  route: RouteScore;
  summary_text: string[];
  shape: { type: "LineString"; coordinates: [number, number][] }; // [lon, lat]
  stops: StopOnRoute[];
  vehicles: LiveVehicle[];
  headway_histogram: { bin_width_s: number; sched_headway_s: number | null; bins: HistBin[] };
}

export interface HourCell {
  hour: number;
  reliability_index: number | null;
  ewt_s: number | null;
  ghost_rate: number | null;
  ping_gap_p90_s: number | null;
  n_headways: number;
}

export interface RouteHourly {
  route_id: string;
  day_types: { weekday?: HourCell[]; weekend?: HourCell[] };
}

export interface StopHit { stop_id: string; name: string; lat: number; lon: number; routes: string[]; }
export interface StopSearch { stops: StopHit[]; }

export interface Arrival {
  route_id: string;
  route_short_name: string;
  vehicle_id: string;
  eta_min: number;
  p10_min: number;
  p90_min: number;
  confidence: Confidence;
  fallback_level: number;
  last_ping_age_s: number;
  text: string;
}

export interface StopEta { stop_id: string; stop_name: string; generated_at: string; arrivals: Arrival[]; }

export type HealthKey = "freshness" | "duplicate_ratio" | "ping_gap_p90" | "missing_trip_rate" | "stale_share" | "invalid_share";

export interface NearbyArrival { route_short_name: string; eta_min: number; p10_min: number; p90_min: number; confidence: Confidence; }
export interface NearbyStop {
  stop_id: string; name: string; lat: number; lon: number;
  distance_m: number; routes: string[]; next: NearbyArrival[];
}
export interface NearbyStops { center: { lat: number; lon: number }; stops: NearbyStop[]; }

export interface HealthCheck {
  key: HealthKey;
  label: string;
  value: number | null;
  unit: "s" | "ratio";
  status: Status;
  threshold_text: string;
  plain: string;
}

export interface HealthPoint {
  hour_start: string;
  n_fetches: number;
  freshness_median_s: number | null;
  duplicate_ratio: number | null;
  ping_gap_p90_s: number | null;
  missing_trip_rate: number | null;
  stale_share: number | null;
  invalid_share: number | null;
}

export interface FeedHealth {
  window_start: string;
  window_end: string;
  checks: HealthCheck[];
  series: HealthPoint[];
  totals: { n_fetches: number; n_duplicate_fetches: number; n_kept: number; n_stale: number; n_invalid: number; n_dup_ping: number };
}

export interface BacktestRow { horizon_min: number; n: number; mae_s: number; baseline_mae_s: number; coverage: number; median_width_s: number; }

export interface Backtest {
  holdout_date: string;
  target_coverage: number;
  pooled: BacktestRow;
  horizons: BacktestRow[];
  verdict_text: string;
}

export interface Commute {
  memory_text: string | null;
  source_line: string | null;
  route: RouteScore | null;
  stop: { stop_id: string; name: string } | null;
  arrivals: Arrival[];
  hint: string | null;
}
export interface AskResult { answer: string | null; message: string | null; }
