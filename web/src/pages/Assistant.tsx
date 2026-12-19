import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, askMe, COMMUTE_ROUTE_KEY, forgetMe, getCommute, saveCommute, useApi } from "../api";
import { CONF_COLOR } from "../components/ConfidencePill";
import ScoreBadge from "../components/ScoreBadge";
import { Loading } from "../components/States";
import { rangeText } from "../format";

const QUICK_PROMPTS = [
  "What do you remember about me?",
  "Which route and stop do I usually take?",
  "What time is my morning bus?",
];

export default function Assistant() {
  const c = useApi(getCommute, []);
  const [note, setNote] = useState("");
  const [q, setQ] = useState("");
  const [history, setHistory] = useState<{ q: string; a: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [waiting, setWaiting] = useState(false);

  const saved = !!c.data?.memory_text;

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

  const run = async (fn: () => Promise<unknown>, after?: () => void) => {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      after?.();
    } catch (e) {
      setErr((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  const handleSave = () => run(() => saveCommute(note.trim()), () => { setNote(""); setWaiting(true); });
  const handleAsk = (question: string) => {
    const trimmed = question.trim();
    if (!trimmed) return;
    run(async () => {
      const r = await askMe(trimmed);
      setHistory((prev) => [...prev, { q: trimmed, a: r.answer ?? r.message ?? "No answer." }]);
      setQ("");
    });
  };
  const handleForget = () => {
    if (!window.confirm("Forget everything Geniffy remembers about your commute? This can't be undone.")) return;
    run(forgetMe, () => { setHistory([]); c.retry(); });
  };

  if (c.loading) return <section><Loading lines={4} /></section>;
  if (!c.data) {
    const off = (c.error as ApiError | undefined)?.status === 503;
    return (
      <section>
        <h1>Commute Assistant</h1>
        <div className="empty">
          {off ? c.error!.message : "Commute Assistant is unavailable right now."}
        </div>
      </section>
    );
  }

  const d = c.data;

  return (
    <section style={{ maxWidth: 720, margin: "0 auto" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
        <div>
          <h1>Commute Assistant</h1>
          <p className="muted small" style={{ margin: 0 }}>Powered by Geniffy · personalized route & arrival memory</p>
        </div>
        {saved && (
          <div style={{ textAlign: "right" }}>
            <button className="btn-danger small" onClick={handleForget} disabled={busy}>Forget me</button>
            <p className="muted small" style={{ margin: "0.25rem 0 0", maxWidth: 280 }}>
              Deletes your saved commute and everything Geniffy remembers about you from this browser's rider space.
            </p>
          </div>
        )}
      </div>

      <div className="card" style={{ borderColor: saved ? "var(--border-lime)" : "var(--border-subtle)" }}>
        <p className="small" style={{ color: "var(--accent-lime)", fontWeight: 700, marginTop: 0 }}>
          {saved ? "SAVED COMMUTE" : "TEACH YOUR ASSISTANT"}
        </p>
        {waiting && !saved ? (
          <p className="muted">Saving your commute…</p>
        ) : !d.memory_text ? (
          <div>
            <textarea
              className="search"
              rows={2}
              maxLength={300}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Describe your commute, e.g. 867 from Civil Lines around 8:10 on weekdays"
              aria-label="Describe your commute"
            />
            <button className="btn-lime" onClick={handleSave} disabled={busy || !note.trim()}>Save commute</button>
          </div>
        ) : (
          <div>
            <p style={{ fontSize: "1.05rem", fontWeight: 600, marginTop: 0 }}>“{d.memory_text}”</p>
            {d.route && (
              <p>
                <Link to={`/routes/${d.route.route_id}`} className="chip">{d.route.short_name}</Link>{" "}
                <ScoreBadge index={d.route.reliability_index} label={d.route.label} lowSample={d.route.low_sample} />{" "}
                <span className="muted small">from {d.route.n_headways.toLocaleString("en-IN")} gaps</span>
              </p>
            )}
            {d.stop && <p className="small">At <Link to={`/stops/${d.stop.stop_id}`}>{d.stop.name}</Link>:</p>}
            {d.route && d.stop && (
              d.arrivals.length ? (
                <div className="chips">
                  {d.arrivals.map((a, i) => (
                    <span key={i} className="range-chip" style={{ borderColor: CONF_COLOR[a.confidence] }}>
                      <b>{a.route_short_name}</b> {rangeText(a)}
                    </span>
                  ))}
                </div>
              ) : (
                <p className="muted small">No buses on your route in the next hour.</p>
              )
            )}
            {d.hint && <p className="muted small">{d.hint}</p>}
          </div>
        )}
      </div>

      <div className="card">
        <p className="small" style={{ color: "var(--accent-lime)", fontWeight: 700, marginTop: 0 }}>ASK GENIFFY</p>
        <div className="chips" style={{ marginBottom: "0.75rem" }}>
          {QUICK_PROMPTS.map((p) => (
            <button key={p} className="small" onClick={() => handleAsk(p)} disabled={busy}>{p}</button>
          ))}
        </div>

        <div className="chat-stack">
          {history.length === 0 && (
            <div className="chat-bubble-ai muted small">
              Ask me anything about your saved commute, route, or stop.
            </div>
          )}
          {history.map((item, idx) => (
            <div key={idx} className="chat-stack" style={{ margin: 0 }}>
              <div className="chat-bubble-user">{item.q}</div>
              <div className="chat-bubble-ai">{item.a}</div>
            </div>
          ))}
        </div>

        <form className="chat-bar" onSubmit={(e) => { e.preventDefault(); handleAsk(q); }}>
          <input
            className="search"
            value={q}
            maxLength={300}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Ask Geniffy about your commute..."
            aria-label="Ask Geniffy about your commute"
          />
          <button type="submit" className="btn-lime" disabled={busy || !q.trim()}>Ask</button>
        </form>
        {err && <p className="error-box" role="alert">{err}</p>}
      </div>
    </section>
  );
}
