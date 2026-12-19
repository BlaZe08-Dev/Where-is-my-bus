import { getBacktest, useApi } from "../api";
import { EmptyState, ErrorBox, Loading } from "../components/States";
import { pct } from "../format";
import type { BacktestRow } from "../types";

function BacktestBlock() {
  const { data, error, loading, retry } = useApi(getBacktest, []);
  if (loading) return <Loading lines={4} />;
  if (error?.status === 404) return <EmptyState>The back-test has not run yet. It runs when the worker starts and every night at 03:00.</EmptyState>;
  if (error || !data) return <ErrorBox error={error!} retry={retry} />;
  const p = data.pooled;
  const row = (r: BacktestRow, name: string) => (
    <tr key={name}>
      <td>{name}</td><td>{r.n.toLocaleString("en-IN")}</td><td>{pct(r.coverage)}</td>
      <td>{Math.round(r.mae_s)} s</td><td>{Math.round(r.baseline_mae_s)} s</td><td>{Math.round(r.median_width_s / 60 * 10) / 10} min</td>
    </tr>
  );
  return (
    <div className="card">
      <p><strong>{data.verdict_text}</strong></p>
      <p className="muted small">Evaluation window: {data.holdout_date} (hold-out day) · sample count: {p.n.toLocaleString("en-IN")} arrivals.</p>
      <div className="coverage" role="img" aria-label={`Measured coverage ${pct(p.coverage, 1)} against a target of ${pct(data.target_coverage)}`}>
        <div className="coverage-fill" style={{ width: pct(p.coverage, 1) }} />
        <div className="coverage-target" style={{ left: pct(data.target_coverage) }} />
      </div>
      <p className="small">
        Measured coverage <b>{pct(p.coverage, 1)}</b> against an <b>{pct(data.target_coverage)}</b> target{" "}
        ({p.coverage < data.target_coverage ? "below target" : "at or above target"}; red line) ·{" "}
        arrives within this range about {pct(p.coverage)} of the time in our back-test
      </p>
      {p.coverage < 0.7 && <p className="warn-box">Our ranges are too narrow. Treat them as optimistic.</p>}
      <div className="table-scroll">
        <table>
          <thead><tr><th>Predicted</th><th>Arrivals</th><th>Arrived in range</th><th>Typical error</th><th>Simple guess error</th><th>Range width</th></tr></thead>
          <tbody>
            {data.horizons.map((r) => row(r, `${r.horizon_min} min ahead`))}
            {row(p, "All")}
          </tbody>
        </table>
      </div>
      <p className="muted small">Typical error = mean absolute error of our central estimate. Simple guess = remaining distance ÷ the route's average speed.</p>
    </div>
  );
}

export default function Methodology() {
  return (
    <section className="prose">
      <h1>Methodology</h1>
      <p>Every number on BusTruth is defined here. We use simple statistics only: averages, percentiles and resampling. No machine learning.</p>

      <h2>How well do our arrival ranges hold up?</h2>
      <BacktestBlock />

      <h2>We never call a bus "late" against the timetable</h2>
      <p>Delhi's published stop times are a constant-speed estimate, not a real plan. So we judge routes on what we actually observed: the gaps between buses, buses that were scheduled but never showed up, and how often the feed goes quiet. The timetable is used only for the planned spacing between buses, the hours of service, and whether a bus should be running.</p>

      <h2>Cleaning the feed</h2>
      <p>Every fetch is logged. We drop snapshots identical to the previous one, positions with no bus id or outside Delhi, positions more than 2 minutes old, and positions we already stored. These counts are on the Feed health page.</p>

      <h2>The measures</h2>
      <dl>
        <dt>Extra wait</dt>
        <dd>If you turn up at a random time, your average wait depends on the gaps between buses: average of (gap²) ÷ (2 × average gap). Uneven gaps make you wait longer even when the number of buses is the same. Extra wait is this for the real gaps minus the same for the timetable gaps. It can be negative. (Experts call it Excess Wait Time, EWT.)</dd>
        <dt>Ghost windows</dt>
        <dd>We split each route's service hours into 15-minute windows. A window is a ghost if at least one bus was scheduled but no bus on that route was visible at all. One visible bus anywhere clears the window, so this is conservative.</dd>
        <dt>Bunching</dt>
        <dd>The share of gaps between buses that are under half the planned spacing for that hour.</dd>
        <dt>Ping gaps</dt>
        <dd>The 90th percentile of the time between two position reports from the same bus. With a 30-second feed it mostly reflects the polling interval.</dd>
      </dl>

      <h2>Reliability index (0–100)</h2>
      <pre>{`P_ewt   = 50 · clip(ewt_s / sched_headway_s, 0, 1)
P_ghost = 30 · clip(ghost_rate / 0.5, 0, 1)
P_gap   = 20 · clip((ping_gap_p90_s − 30) / 150, 0, 1)
reliability_index = clip(100 − P_ewt − P_ghost − P_gap, 0, 100)`}</pre>
      <p>So an extra wait equal to a full planned gap costs 50 points; ghost windows in half the service hours cost 30; position reports 180 s or more apart (90th percentile) cost 20. <b>Good</b> is 80 or more, <b>Fair</b> 60–79, <b>Poor</b> under 60. Every score shows how many gaps between buses it is based on; under 30 it is greyed out as "not enough data".</p>

      <h2>Arrival time as a range</h2>
      <p>For each bus we take its latest position and add up the time each remaining stretch of road took on past trips at the same hour and day type. We draw 500 combinations of those past times (stretches of the same trip tend to be slow or fast together) and report the 10th–90th percentile range: "about 6 min (4–9)" means half the draws said 6 min or less, and buses arrive within this range about 74% of the time in our back-test (measured coverage 73.9% against an 80% target, below target; n = 9,651 arrivals on hold-out 2026-12-18). If a stretch has fewer than 20 past trips we fall back to the route's average pace.</p>
      <p>Confidence is <b>low</b> when the bus's last position is over 3 minutes old, when we had to use the all-day route pace, or when the route scores under 50; then we widen the range. It is <b>high</b> when the position is under a minute old, every stretch had enough history, and the route scores 75 or more.</p>
      <p><b>Limitation:</b> the range only knows what past trips did. It can't see today's accident or a bus that breaks down, and it assumes the whole trip runs uniformly fast or slow. The back-test above measures how often that is good enough.</p>

      <h2>What we never do</h2>
      <p>We never rank or name drivers, never republish the raw feed, and never present simulated numbers as real.</p>
    </section>
  );
}
