import { useEffect, useState } from "react";
import { Link, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { ApiError, getNearby, getStopEta, searchStops, useApi } from "../api";
import ConfidencePill, { CONF_COLOR } from "../components/ConfidencePill";
import MyCommute from "../components/MyCommute";
import NearbyMap from "../components/NearbyMap";
import RangeBar from "../components/RangeBar";
import { EmptyState, ErrorBox, Loading } from "../components/States";
import Updated from "../components/Updated";
import { rangeText } from "../format";
import type { Meta, NearbyStops } from "../types";

type Near = { state: "idle" | "loading" | "none" } | { state: "ok"; result: NearbyStops } | { state: "error"; error: ApiError };
const NO_STOPS = "No tracked stops near you. This demo covers a synthetic Delhi network.";

function Arrivals({ stopId }: { stopId: string }) {
  const { data, error, loading, retry } = useApi(() => getStopEta(stopId), [stopId], 30_000);
  if (loading) return <Loading lines={4} />;
  if (!data) return <ErrorBox error={error!} retry={retry} />;
  return (
    <div className="card">
      <h2>{data.stop_name} <span className="muted small">{data.stop_id}</span></h2>
      <p className="muted small"><Updated at={data.generated_at} /> · refreshes every 30 s</p>
      {error && <ErrorBox error={error} retry={retry} />}
      {data.arrivals.length === 0 && <EmptyState>No buses expected in the next hour on routes we track.</EmptyState>}
      <ul className="etas">
        {data.arrivals.map((a) => (
          <li key={a.vehicle_id + a.route_id} className="eta-row">
            <Link to={`/routes/${a.route_id}`} className="chip">{a.route_short_name}</Link>
            <div className="eta-main">
              <div className="eta-text">{a.text}</div>
              <RangeBar p10={a.p10_min} p50={a.eta_min} p90={a.p90_min} confidence={a.confidence} />
            </div>
            <div className="eta-meta">
              <ConfidencePill c={a.confidence} />
              <span className="muted small">last ping {a.last_ping_age_s} s ago</span>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function StopEta() {
  const { stopId } = useParams();
  const meta = useOutletContext<Meta | null>();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [near, setNear] = useState<Near>({ state: "idle" });

  useEffect(() => {
    const id = setTimeout(() => setDebounced(q.trim()), 250);
    return () => clearTimeout(id);
  }, [q]);
  const search = useApi(() => (debounced ? searchStops(debounced) : Promise.resolve(null)), [debounced]);

  const findNear = async (lat: number, lon: number) => {
    setNear({ state: "loading" });
    try {
      let r = await getNearby(lat, lon);
      if (r.stops.length === 0) r = await getNearby(lat, lon, 3000); // FRONTEND.md: retry wider before giving up
      setNear(r.stops.length ? { state: "ok", result: r } : { state: "none" });
    } catch (e) {
      setNear({ state: "error", error: e as ApiError });
    }
  };
  const nearMe = () => {
    if (!navigator.geolocation) return setNear({ state: "none" });
    setNear({ state: "loading" });
    navigator.geolocation.getCurrentPosition(
      (p) => findNear(p.coords.latitude, p.coords.longitude),
      () => setNear({ state: "none" }),
      { timeout: 10_000 },
    );
  };
  const demo = () => meta && findNear(meta.map_center[0], meta.map_center[1]);
  const demoBtn = <button onClick={demo} disabled={!meta}>Use demo location</button>;

  return (
    <section>
      <h1>Stop arrivals</h1>
      <p className="muted">Arrival times as a range, with how much to trust them.</p>
      <MyCommute />
      <div className="near-buttons">
        <button onClick={nearMe}>Near me</button>
        {demoBtn}
      </div>
      <input className="search" type="search" placeholder="Search stops by name or id" value={q}
        onChange={(e) => setQ(e.target.value)} aria-label="Search stops" />
      {search.loading && debounced && <Loading lines={2} />}
      {search.error && <ErrorBox error={search.error} retry={search.retry} />}
      {search.data && (search.data.stops.length === 0
        ? <EmptyState>No stops match "{debounced}".</EmptyState>
        : <ul className="results">
            {search.data.stops.map((s) => (
              <li key={s.stop_id}><Link to={`/stops/${s.stop_id}`} onClick={() => setQ("")}>{s.name}</Link>{" "}
                <span className="muted small">{s.stop_id} · routes {s.routes.join(", ")}</span></li>
            ))}
          </ul>)}

      {stopId && <Arrivals stopId={stopId} />}

      {near.state === "loading" && <Loading lines={3} />}
      {near.state === "error" && <ErrorBox error={near.error} />}
      {near.state === "none" && <EmptyState>{NO_STOPS} {demoBtn}</EmptyState>}
      {near.state === "ok" && (
        <div className="card">
          <h2>Stops nearby</h2>
          <NearbyMap result={near.result} onStop={(id) => navigate(`/stops/${id}`)} onPick={findNear} />
          <p className="muted small">Tap a stop to see all its arrivals, or tap anywhere else to search there.</p>
          <ul className="nearby">
            {near.result.stops.map((s) => (
              <li key={s.stop_id}>
                <Link to={`/stops/${s.stop_id}`}><b>{s.name}</b></Link> <span className="muted small">{s.distance_m} m</span>
                <div className="chips">
                  {s.next.length === 0 && <span className="muted small">No buses in the next hour</span>}
                  {s.next.map((a, i) => (
                    <span key={i} className="range-chip" style={{ borderColor: CONF_COLOR[a.confidence] }} title={`${a.confidence} confidence`}>
                      <b>{a.route_short_name}</b> {rangeText(a)}
                    </span>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
      {!stopId && near.state === "idle" && !debounced && <p className="muted">Search for a stop, or find stops near you.</p>}
    </section>
  );
}
