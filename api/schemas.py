"""Pydantic response models. Mirrors docs/API.md exactly; web/src/types.ts mirrors this file."""
from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

Label = Literal["Good", "Fair", "Poor"]
ConfidenceT = Literal["high", "medium", "low"]
Status = Literal["ok", "warn", "bad"]


class Meta(BaseModel):
    data_mode: Literal["simulated", "live"]
    feed_source: Literal["sim", "otd"]
    city_name: str
    now: str
    first_service_date: str | None
    holdout_date: str | None
    n_routes: int
    built_at: str | None
    map_center: list[float]                 # [lat, lon]


class RouteScore(BaseModel):
    route_id: str
    short_name: str
    long_name: str
    reliability_index: float | None
    label: Label | None
    low_sample: bool
    ewt_s: float | None
    ghost_rate: float | None
    ping_gap_p90_s: float | None
    bunching_share: float | None
    sched_headway_s: float | None
    mean_headway_s: float | None
    n_headways: int
    n_passages: int
    n_days: int
    last_updated: str | None


class RoutesResponse(BaseModel):
    generated_at: str
    routes: list[RouteScore]


class LineStringGeo(BaseModel):
    type: Literal["LineString"] = "LineString"
    coordinates: list[list[float]]          # [lon, lat]


class StopOnRoute(BaseModel):
    stop_id: str
    name: str
    sequence: int
    lat: float
    lon: float
    dist_m: float


class LiveVehicle(BaseModel):
    vehicle_id: str
    trip_key: str
    lat: float
    lon: float
    last_ping: str
    last_ping_age_s: int


class HistBin(BaseModel):
    start_s: int
    count: int


class HeadwayHistogram(BaseModel):
    bin_width_s: int
    sched_headway_s: float | None
    bins: list[HistBin]


class RouteDetail(BaseModel):
    route: RouteScore
    summary_text: list[str]
    shape: LineStringGeo
    stops: list[StopOnRoute]
    vehicles: list[LiveVehicle]
    headway_histogram: HeadwayHistogram


class HourCell(BaseModel):
    hour: int
    reliability_index: float | None
    ewt_s: float | None
    ghost_rate: float | None
    ping_gap_p90_s: float | None
    n_headways: int


class RouteHourly(BaseModel):
    route_id: str
    day_types: dict[Literal["weekday", "weekend"], list[HourCell]]


class StopHit(BaseModel):
    stop_id: str
    name: str
    lat: float
    lon: float
    routes: list[str]


class StopSearch(BaseModel):
    stops: list[StopHit]


class Arrival(BaseModel):
    route_id: str
    route_short_name: str
    vehicle_id: str
    eta_min: int
    p10_min: int
    p90_min: int
    confidence: ConfidenceT
    fallback_level: int
    last_ping_age_s: int
    text: str


class StopEta(BaseModel):
    stop_id: str
    stop_name: str
    generated_at: str
    arrivals: list[Arrival]


class NearbyArrival(BaseModel):
    route_short_name: str
    eta_min: int
    p10_min: int
    p90_min: int
    confidence: ConfidenceT


class NearbyStop(BaseModel):
    stop_id: str
    name: str
    lat: float
    lon: float
    distance_m: int
    routes: list[str]
    next: list[NearbyArrival]


class LatLon(BaseModel):
    lat: float
    lon: float


class NearbyStops(BaseModel):
    center: LatLon
    stops: list[NearbyStop]


class HealthCheck(BaseModel):
    key: Literal["freshness", "duplicate_ratio", "ping_gap_p90", "missing_trip_rate", "stale_share", "invalid_share"]
    label: str
    value: float | None
    unit: Literal["s", "ratio"]
    status: Status
    threshold_text: str
    plain: str


class HealthPoint(BaseModel):
    hour_start: str
    n_fetches: int
    freshness_median_s: float | None
    duplicate_ratio: float | None
    ping_gap_p90_s: float | None
    missing_trip_rate: float | None
    stale_share: float | None
    invalid_share: float | None


class HealthTotals(BaseModel):
    n_fetches: int
    n_duplicate_fetches: int
    n_kept: int
    n_stale: int
    n_invalid: int
    n_dup_ping: int


class FeedHealth(BaseModel):
    window_start: str
    window_end: str
    checks: list[HealthCheck]
    series: list[HealthPoint]
    totals: HealthTotals


class BacktestRow(BaseModel):
    horizon_min: int
    n: int
    mae_s: float
    baseline_mae_s: float
    coverage: float
    median_width_s: float


class Backtest(BaseModel):
    holdout_date: str
    target_coverage: float
    pooled: BacktestRow
    horizons: list[BacktestRow]
    verdict_text: str


class CommuteIn(BaseModel):
    rider_id: UUID
    text: str = Field(min_length=1, max_length=300)


class AskIn(BaseModel):
    rider_id: UUID
    question: str = Field(min_length=1, max_length=300)


class AskOut(BaseModel):
    answer: str | None
    message: str | None


class CommuteStop(BaseModel):
    stop_id: str
    name: str


class CommuteOut(BaseModel):
    memory_text: str | None
    source_line: str | None
    route: RouteScore | None
    stop: CommuteStop | None
    arrivals: list[Arrival]
    hint: str | None
