import { Link, useOutletContext, useParams } from "react-router-dom";
import { COMMUTE_ROUTE_KEY, getRoute, getRouteHourly, useApi } from "../api";
import HeadwayHistogram from "../components/HeadwayHistogram";
import HourlyHeatmap from "../components/HourlyHeatmap";
import RouteMap from "../components/RouteMap";
import ScoreBadge from "../components/ScoreBadge";
import { EmptyState, ErrorBox, Loading } from "../components/States";
import Updated from "../components/Updated";
import { num } from "../format";
import type { Meta } from "../types";

export default function RouteDetail() {
  const { routeId = "" } = useParams();
  const meta = useOutletContext<Meta | null>();
  const d = useApi(async () => ({ detail: await getRoute(routeId), at: new Date() }), [routeId], 30_000);
  const h = useApi(() => getRouteHourly(routeId), [routeId]);

  if (d.loading) return <section><Loading lines={8} /></section>;
  if (!d.data) return <section>{d.error && <ErrorBox error={d.error} retry={d.retry} />}<Link to="/">← All routes</Link></section>;
  const { detail, at } = d.data;
  const r = detail.route;
  const newest = detail.vehicles.length ? Math.min(...detail.vehicles.map((v) => v.last_ping_age_s)) : null;

  return (
    <section>
      <Link to="/">← All routes</Link>
      {localStorage.getItem(COMMUTE_ROUTE_KEY) === r.route_id && <p className="muted small">★ Your commute route</p>}
      <h1>{r.short_name} <span className="muted">{r.long_name}</span></h1>
      <p><ScoreBadge index={r.reliability_index} label={r.label} lowSample={r.low_sample} />{" "}
        <span className="muted">from {num(r.n_headways)} gaps between buses over {r.n_days} days</span></p>
      {d.error && <ErrorBox error={d.error} retry={d.retry} />}
      <ul className="summary">{detail.summary_text.map((t) => <li key={t}>{t}</li>)}</ul>

      <h2>Live map</h2>
      <p className="muted small">
        {detail.vehicles.length
          ? `${detail.vehicles.length} buses seen in the last 5 min · newest ping ${newest} s ago · `
          : "No buses seen on this route in the last 5 min · "}
        <Updated at={at} /> · tap a stop for arrival times
      </p>
      <p className="muted small">
        Source: {meta?.data_mode === "live" ? "Delhi OTD live feed" : "simulated feed (synthetic network)"}
      </p>
      <RouteMap detail={detail} />

      <h2>Reliability by hour</h2>
      {h.loading && <Loading lines={2} />}
      {h.error && <ErrorBox error={h.error} retry={h.retry} />}
      {h.data && <HourlyHeatmap hourly={h.data} />}

      <h2>Gaps between buses</h2>
      {detail.headway_histogram.bins.length
        ? <HeadwayHistogram hist={detail.headway_histogram} />
        : <EmptyState>No gaps between buses recorded yet.</EmptyState>}
    </section>
  );
}
