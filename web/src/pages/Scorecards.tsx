import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { getRoutes, useApi } from "../api";
import ScoreBadge from "../components/ScoreBadge";
import { EmptyState, ErrorBox, Loading } from "../components/States";
import Updated from "../components/Updated";
import { mins, num, pct } from "../format";
import type { RouteScore, RouteSort } from "../types";

const COLS: [string, RouteSort | null][] = [
  ["Route", "route_id"], ["Reliability", "reliability_index"], ["Extra wait", "ewt_s"],
  ["Ghost windows", "ghost_rate"], ["Bunching", null], ["Sample", null],
];
const sample = (r: RouteScore) => `${num(r.n_headways)} gaps · ${r.n_days} days`;

export default function Scorecards() {
  const [sort, setSort] = useState<RouteSort>("reliability_index");
  const [order, setOrder] = useState<"asc" | "desc">("asc");
  const { data, error, loading, retry } = useApi(() => getRoutes(sort, order), [sort, order]);
  const navigate = useNavigate();
  const open = (r: RouteScore) => navigate(`/routes/${r.route_id}`);
  const clickSort = (s: RouteSort) => {
    if (s === sort) setOrder(order === "asc" ? "desc" : "asc");
    else { setSort(s); setOrder("asc"); }
  };

  return (
    <section>
      <h1>Route scorecards</h1>
      <p className="muted">How reliable each route really is, judged on observed gaps between buses, not the timetable. {data && <Updated at={data.generated_at} />}</p>
      {loading && <Loading lines={6} />}
      {error && <ErrorBox error={error} retry={retry} />}
      {data && data.routes.length === 0 && <EmptyState>No routes scored yet. The worker scores routes after the first processing run.</EmptyState>}
      {data && data.routes.length > 0 && (
        <>
          <table className="scores">
            <thead>
              <tr>
                {COLS.map(([label, key]) => (
                  <th key={label} aria-sort={key === sort ? (order === "asc" ? "ascending" : "descending") : undefined}>
                    {key ? <button className="th-btn" onClick={() => clickSort(key)}>{label}{key === sort ? (order === "asc" ? " ▲" : " ▼") : ""}</button> : label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.routes.map((r) => (
                <tr key={r.route_id} className={r.low_sample ? "low" : ""} onClick={() => open(r)} tabIndex={0}
                  onKeyDown={(e) => e.key === "Enter" && open(r)}>
                  <td><strong>{r.short_name}</strong> <span className="muted">{r.long_name}</span></td>
                  <td><ScoreBadge index={r.reliability_index} label={r.label} lowSample={r.low_sample} /></td>
                  <td>{mins(r.ewt_s)}</td>
                  <td>{pct(r.ghost_rate)}</td>
                  <td>{pct(r.bunching_share)}</td>
                  <td className="muted">{sample(r)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="sort-mobile">
            <label>Sort by{" "}
              <select value={`${sort}:${order}`} onChange={(e) => { const [s, o] = e.target.value.split(":"); setSort(s as RouteSort); setOrder(o as "asc" | "desc"); }}>
                <option value="reliability_index:asc">Least reliable first</option>
                <option value="reliability_index:desc">Most reliable first</option>
                <option value="ewt_s:desc">Longest extra wait</option>
                <option value="ghost_rate:desc">Most ghost windows</option>
                <option value="route_id:asc">Route</option>
              </select>
            </label>
          </div>
          <div className="route-cards">
            {data.routes.map((r) => (
              <button key={r.route_id} className={`card route-card${r.low_sample ? " low" : ""}`} onClick={() => open(r)}>
                <div className="route-card-head"><strong>{r.short_name}</strong> <ScoreBadge index={r.reliability_index} label={r.label} lowSample={r.low_sample} /></div>
                <div className="muted">{r.long_name}</div>
                <div className="route-card-stats">
                  <span>Extra wait <b>{mins(r.ewt_s)}</b></span>
                  <span>Ghost <b>{pct(r.ghost_rate)}</b></span>
                  <span>Bunching <b>{pct(r.bunching_share)}</b></span>
                </div>
                <div className="muted small">{sample(r)}</div>
              </button>
            ))}
          </div>
          <p className="muted small">Extra wait: how much longer riders wait than the timetable spacing implies. Ghost windows: 15-minute windows with a bus scheduled but none visible. Bunching: gaps under half the timetable spacing.</p>
        </>
      )}
    </section>
  );
}
