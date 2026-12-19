import { getFeedHealth, useApi } from "../api";
import HealthCard from "../components/HealthCard";
import { EmptyState, ErrorBox, Loading } from "../components/States";
import Updated from "../components/Updated";
import { istTime, num } from "../format";

export default function FeedHealth() {
  const { data, error, loading, retry } = useApi(getFeedHealth, []);
  return (
    <section>
      <h1>Feed health</h1>
      <p className="muted">How trustworthy the raw real-time feed itself is, over the last 24 hours.{" "}
        {data && <>{istTime(data.window_start)} yesterday to {istTime(data.window_end)} today. <Updated at={data.window_end} /></>}</p>
      {loading && <Loading lines={6} />}
      {error && <ErrorBox error={error} retry={retry} />}
      {data && data.totals.n_fetches === 0 && <EmptyState>No feed fetches in the last 24 hours yet.</EmptyState>}
      {data && data.totals.n_fetches > 0 && (
        <>
          <div className="totals">
            <span><b>{num(data.totals.n_fetches)}</b> fetches</span>
            <span><b>{num(data.totals.n_duplicate_fetches)}</b> duplicate snapshots</span>
            <span><b>{num(data.totals.n_kept)}</b> positions kept</span>
            <span><b>{num(data.totals.n_stale)}</b> stale dropped</span>
            <span><b>{num(data.totals.n_invalid)}</b> invalid dropped</span>
            <span><b>{num(data.totals.n_dup_ping)}</b> repeated dropped</span>
          </div>
          <div className="grid">
            {data.checks.map((c) => <HealthCard key={c.key} check={c} series={data.series} />)}
          </div>
        </>
      )}
    </section>
  );
}
