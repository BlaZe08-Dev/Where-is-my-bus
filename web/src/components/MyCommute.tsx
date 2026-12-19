import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, askMe, COMMUTE_ROUTE_KEY, forgetMe, getCommute, saveCommute, useApi } from "../api";
import { CONF_COLOR } from "./ConfidencePill";
import ScoreBadge from "./ScoreBadge";
import { Loading } from "./States";
import { rangeText } from "../format";

export default function MyCommute() {
  const c = useApi(getCommute, []);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [q, setQ] = useState("What do you remember about me?");
  const [answer, setAnswer] = useState<string | null>(null);
  const [waiting, setWaiting] = useState(false);
  const saved = !!c.data?.memory_text;
  // Geniffy takes ~5-10 s to index a new note: re-check until it appears (max ~40 s)
  useEffect(() => {
    if (!waiting) return;
    if (saved) return setWaiting(false);
    const n = { tries: 0 };
    const id = setInterval(() => (++n.tries > 12 ? setWaiting(false) : c.retry()), 3000);
    return () => clearInterval(id);
  }, [waiting, saved]); // eslint-disable-line react-hooks/exhaustive-deps
  const routeId = c.data?.route?.route_id;
  useEffect(() => {
    if (routeId) localStorage.setItem(COMMUTE_ROUTE_KEY, routeId);
  }, [routeId]);

  if (waiting && !saved) return <div className="card"><h2>My commute</h2><p className="muted">Saving your commute…</p></div>;
  if (c.loading) return <Loading lines={2} />;
  if (!c.data) {
    const off = (c.error as ApiError | undefined)?.status === 503;
    return <p className="muted small">{off ? c.error!.message : "My commute is unavailable right now."}</p>;
  }
  const d = c.data;
  const run = async (fn: () => Promise<unknown>, after?: () => void) => {
    setBusy(true); setErr(null);
    try { await fn(); after?.(); } catch (e) { setErr((e as ApiError).message); }
    setBusy(false);
  };
  const save = () => run(() => saveCommute(text.trim()), () => { setText(""); setWaiting(true); });
  const ask = () => run(async () => { const r = await askMe(q); setAnswer(r.answer ?? r.message ?? "No answer."); });
  const forget = () => {
    if (!window.confirm("Forget everything Geniffy remembers about your commute? This can't be undone.")) return;
    run(forgetMe, () => { setAnswer(null); c.retry(); });
  };

  return (
    <div className="card">
      <h2>My commute</h2>
      {!d.memory_text ? (
        <div>
          <textarea className="search" maxLength={300} rows={2} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Describe your commute, e.g. 867 from Civil Lines around 8:10 on weekdays" aria-label="Describe your commute" />
          <button onClick={save} disabled={busy || !text.trim()}>Save</button>
        </div>
      ) : (
        <div>
          <p>{d.memory_text}</p>
          {d.route && <p><Link to={`/routes/${d.route.route_id}`} className="chip">{d.route.short_name}</Link>{" "}
            <ScoreBadge index={d.route.reliability_index} label={d.route.label} lowSample={d.route.low_sample} />{" "}
            <span className="muted small">from {d.route.n_headways.toLocaleString("en-IN")} gaps between buses</span></p>}
          {d.stop && <p className="small">At <Link to={`/stops/${d.stop.stop_id}`}>{d.stop.name}</Link>:</p>}
          {d.route && d.stop && (d.arrivals.length
            ? <div className="chips">{d.arrivals.map((a, i) => (
                <span key={i} className="range-chip" style={{ borderColor: CONF_COLOR[a.confidence] }} title={`${a.confidence} confidence`}>
                  <b>{a.route_short_name}</b> {rangeText(a)}
                </span>))}</div>
            : <p className="muted small">No buses on your route in the next hour.</p>)}
          {d.hint && <p className="muted small">{d.hint}</p>}
          {d.source_line && <p className="muted small">{d.source_line} · Remembered by Geniffy</p>}
        </div>
      )}
      <details>
        <summary className="small">What does Geniffy remember?</summary>
        <input className="search" value={q} maxLength={300} onChange={(e) => setQ(e.target.value)} aria-label="Ask about your commute" />
        <button onClick={ask} disabled={busy || !q.trim()}>Ask</button>{" "}
        <button onClick={forget} disabled={busy}>Forget me</button>
        <p className="muted small" style={{ margin: "0.25rem 0 0" }}>
          Deletes your saved commute and everything Geniffy remembers about you from this browser's rider space.
        </p>
        {answer && <p>{answer}</p>}
      </details>
      {err && <p className="error-box" role="alert">{err}</p>}
    </div>
  );
}
