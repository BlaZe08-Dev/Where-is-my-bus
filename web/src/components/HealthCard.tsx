import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { HealthCheck, HealthKey, HealthPoint, Status } from "../types";

const SERIES: Record<HealthKey, keyof HealthPoint> = {
  freshness: "freshness_median_s",
  duplicate_ratio: "duplicate_ratio",
  ping_gap_p90: "ping_gap_p90_s",
  missing_trip_rate: "missing_trip_rate",
  stale_share: "stale_share",
  invalid_share: "invalid_share",
};
const STATUS: Record<Status, [string, string]> = { ok: ["#1a7f37", "OK"], warn: ["#b26a00", "Warning"], bad: ["#c62828", "Bad"] };

const fmt = (v: number | null, unit: "s" | "ratio") =>
  v == null ? "—" : unit === "s" ? `${Math.round(v)} s` : `${(v * 100).toFixed(v < 0.01 ? 2 : 1)}%`;

export default function HealthCard({ check, series }: { check: HealthCheck; series: HealthPoint[] }) {
  const [color, word] = STATUS[check.status];
  const key = SERIES[check.key];
  const data = series.map((p) => ({ hour: p.hour_start.slice(11, 16), v: p[key] as number | null }));
  return (
    <article className="card health-card">
      <h2>{check.label}</h2>
      <div className="health-value">{fmt(check.value, check.unit)}</div>
      <div className="status"><span className="dot" style={{ background: color }} /> {word}</div>
      <p>{check.plain}</p>
      <p className="muted">{check.threshold_text}</p>
      <div style={{ height: 140 }}>
        <ResponsiveContainer>
          <LineChart data={data} margin={{ top: 5, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid stroke="#eee" />
            <XAxis dataKey="hour" fontSize={11} interval="preserveStartEnd" />
            <YAxis fontSize={11} width={44} tickFormatter={(v: number) => fmt(v, check.unit)} />
            <Tooltip formatter={(v) => fmt(v as number, check.unit)} />
            <Line dataKey="v" name={check.label} stroke={color} dot={false} isAnimationActive={false} connectNulls />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </article>
  );
}
