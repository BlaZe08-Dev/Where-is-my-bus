import { useState } from "react";
import { Link, useNavigate, useOutletContext } from "react-router-dom";
import { ApiError, saveCommute } from "../api";
import type { Meta } from "../types";

export default function Welcome() {
  const meta = useOutletContext<Meta | null>();
  const navigate = useNavigate();
  const [commute, setCommute] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const start = async () => {
    const trimmed = commute.trim();
    if (!trimmed) {
      navigate("/stops");
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await saveCommute(trimmed);
      navigate("/stops");
    } catch (e) {
      const apiErr = e as ApiError;
      if (apiErr.status === 503) {
        // Geniffy optional: still let rider enter the live map
        navigate("/stops");
      } else {
        setErr(apiErr.message);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="welcome-hero">
      <div className="welcome-badge">
        <span className="logo-dot" />
        {meta ? `${meta.city_name} · ${meta.n_routes} routes tracked` : "GTFS-RT Reliability Auditor"}
      </div>
      <h1>Know When to Trust Your Bus</h1>
      <p className="muted">
        Tracking apps tell you when the bus will come. BusTruth scores every route and shows arrival times as an honest range.
      </p>

      <div className="card" style={{ textAlign: "left", marginTop: "1.25rem" }}>
        <label htmlFor="welcome-commute" className="small" style={{ color: "var(--accent-lime)", fontWeight: 700 }}>
          QUICK COMMUTE SETUP (OPTIONAL)
        </label>
        <textarea
          id="welcome-commute"
          className="search"
          rows={2}
          maxLength={300}
          value={commute}
          onChange={(e) => setCommute(e.target.value)}
          placeholder="e.g. 867 from Saket Police Station around 8:10 on weekdays"
        />
        <p className="muted small" style={{ margin: "0.25rem 0 0" }}>
          Saved anonymously to your browser rider ID—no account needed.
        </p>
      </div>

      {err && <p className="error-box" role="alert">{err}</p>}

      <button className="btn-lime" style={{ width: "100%", padding: "0.85rem", fontSize: "1rem", marginTop: "0.5rem" }}
        onClick={start} disabled={busy}>
        {busy ? "Saving commute…" : "Get Started"}
      </button>

      <p className="small" style={{ marginTop: "1rem" }}>
        <Link to="/">Explore Route Scorecards</Link> · <Link to="/assistant">Open AI Assistant</Link>
      </p>
    </section>
  );
}
