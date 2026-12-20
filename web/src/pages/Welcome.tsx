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
        navigate("/stops");
      } else {
        setErr(apiErr.message);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="hero-shell">
      <div className="hero-grid">
        <div>
          <div className="hero-pill">
            {meta
              ? `${meta.city_name.toUpperCase()} · ${meta.n_routes} ROUTES TRACKED`
              : "HONEST. REALTIME. VERIFIED."}
          </div>

          <h1 className="hero-title">
            YOUR BUS.
            <br />
            YOUR TRUTH.
          </h1>

          <p className="hero-sub">
            Tracking apps tell you when the bus will come. BusTruth scores every route and shows
            arrival times as an honest range.
          </p>

          <div className="card" style={{ margin: "1rem 0" }}>
            <label
              htmlFor="welcome-commute"
              className="small"
              style={{
                display: "block",
                fontFamily: '"Geist Mono", monospace',
                color: "var(--accent-violet)",
                fontWeight: 700,
                marginBottom: "0.35rem",
              }}
            >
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
              Saved anonymously to your browser rider ID, no account needed.
            </p>
          </div>

          {err && (
            <p className="error-box" role="alert">
              {err}
            </p>
          )}

          <div className="hero-cta-row">
            <button type="button" className="btn-split lime" onClick={start} disabled={busy}>
              <span className="btn-split-icon">↗</span>
              <span className="btn-split-label">
                {busy ? "Saving commute…" : "Check Stop ETA"}
              </span>
            </button>

            <Link to="/routes" className="btn-split">
              <span className="btn-split-icon dark">↗</span>
              <span className="btn-split-label">Route Scorecards</span>
            </Link>
          </div>
        </div>

        <div className="hero-stage" aria-label="Animated BusTruth city bus">
          <div className="hero-diag">
            <div className="hero-bus-track">
              <div className="hero-bus">
                <div className="hero-bus-windows">
                  <div className="bus-win" />
                  <div className="bus-win" />
                  <div className="bus-win" />
                  <div className="bus-win" />
                  <div className="bus-win front" />
                </div>
                <div className="hero-bus-livery">
                  <span className="bus-brand">BUSTRUTH · ROUTE 867</span>
                  <span className="bus-range-chip">ABOUT 6 MIN (4–9)</span>
                </div>
                <div className="bus-wheel rear" />
                <div className="bus-wheel front" />
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="hazard-bar" aria-hidden="true" />
    </section>
  );
}
