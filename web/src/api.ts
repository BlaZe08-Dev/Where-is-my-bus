// All fetches go through here (web/CLAUDE.md). Shapes: src/types.ts ↔ docs/API.md.
import { useEffect, useState } from "react";
import type {
  Backtest, FeedHealth, Meta, NearbyStops, RouteDetail, RouteHourly, RouteSort, RoutesResponse,
  StopEta, StopSearch,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function get<T>(path: string): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path);
  } catch {
    throw new ApiError(0, `${path}: network error`);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiError(res.status, body?.detail ?? `${path} failed: ${res.status}`);
  }
  return res.json() as Promise<T>;
}

const enc = encodeURIComponent;
export const getMeta = () => get<Meta>("/api/meta");
export const getRoutes = (sort: RouteSort, order: "asc" | "desc") =>
  get<RoutesResponse>(`/api/routes?sort=${sort}&order=${order}`);
export const getRoute = (id: string) => get<RouteDetail>(`/api/routes/${enc(id)}`);
export const getRouteHourly = (id: string) => get<RouteHourly>(`/api/routes/${enc(id)}/hourly`);
export const searchStops = (q: string) => get<StopSearch>(`/api/stops?q=${enc(q)}`);
export const getNearby = (lat: number, lon: number, radius_m = 800) =>
  get<NearbyStops>(`/api/stops/nearby?lat=${lat}&lon=${lon}&radius_m=${radius_m}`);
export const getStopEta = (id: string) => get<StopEta>(`/api/stops/${enc(id)}/eta`);
export const getFeedHealth = () => get<FeedHealth>("/api/feed/health");
export const getBacktest = () => get<Backtest>("/api/backtest");

export interface ApiState<T> { data?: T; error?: ApiError; loading: boolean; retry: () => void; }

/** Loads `fn` when `deps` change; with `refreshMs`, refetches quietly (keeping the old data). */
export function useApi<T>(fn: () => Promise<T>, deps: unknown[], refreshMs?: number): ApiState<T> {
  const [state, setState] = useState<{ data?: T; error?: ApiError; loading: boolean }>({ loading: true });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    const load = (initial: boolean) => {
      if (initial) setState({ loading: true });
      fn().then(
        (data) => alive && setState({ data, loading: false }),
        (e: ApiError) => alive && setState((s) => ({ data: initial ? undefined : s.data, error: e, loading: false })),
      );
    };
    load(true);
    const id = refreshMs ? setInterval(() => load(false), refreshMs) : undefined;
    return () => { alive = false; clearInterval(id); };
  }, [...deps, tick]); // eslint-disable-line react-hooks/exhaustive-deps
  return { ...state, retry: () => setTick((t) => t + 1) };
}
