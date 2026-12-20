import { Link, useOutletContext } from "react-router-dom";
import { useAppAuth } from "../components/AuthGate";
import type { Meta } from "../types";

export default function Welcome() {
  const meta = useOutletContext<Meta | null>();
  const { isSignedIn } = useAppAuth();

  return (
    <section className="hero-shell">
      <div className="hero-grid">
        <div className="hero-copy">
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

          <div className="hero-cta-row">
            {isSignedIn ? (
              <Link to="/routes" className="btn-split lime">
                <span className="btn-split-icon">↗</span>
                <span className="btn-split-label">Route Scorecards</span>
              </Link>
            ) : (
              <>
                <Link to="/login?mode=signup" className="btn-split lime">
                  <span className="btn-split-icon">↗</span>
                  <span className="btn-split-label">Sign Up</span>
                </Link>
                <Link to="/login" className="btn-split">
                  <span className="btn-split-icon dark">↗</span>
                  <span className="btn-split-label">Sign In</span>
                </Link>
              </>
            )}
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
                  <div className="bus-win front" aria-hidden="true">
                    <svg viewBox="0 0 64 56" className="bus-driver" fill="none">
                      {/* Shoulders / torso */}
                      <path
                        d="M12 56C12 43 20 35 30 35C40 35 46 43 46 56"
                        fill="#4e19f5"
                        stroke="#0d0d0d"
                        strokeWidth="3"
                      />
                      {/* Head */}
                      <circle cx="29" cy="23" r="9.5" fill="#0d0d0d" />
                      {/* Driver cap */}
                      <path
                        d="M19 20C19 13.5 23.5 10 29.5 10C35.5 10 39 13.5 39 20Z"
                        fill="#0d0d0d"
                      />
                      <path d="M35 19H44" stroke="#0d0d0d" strokeWidth="3.5" strokeLinecap="round" />
                      {/* Steering column & wheel */}
                      <path d="M56 56L48 39" stroke="#0d0d0d" strokeWidth="3.5" strokeLinecap="round" />
                      <path d="M43 43L53 35" stroke="#0d0d0d" strokeWidth="3.5" strokeLinecap="round" />
                    </svg>
                  </div>
                </div>
                <div className="hero-bus-livery">
                  <span className="bus-brand">BUSTRUTH · ROUTE 867</span>
                  <span className="bus-range-chip">ABOUT 6 MIN (4–9)</span>
                </div>
                <div className="bus-wheel rear" />
                <div className="bus-wheel front" />
              </div>
              <div className="hero-bus-road" aria-hidden="true" />
            </div>
          </div>
        </div>
      </div>

      <div className="hazard-bar" aria-hidden="true" />
    </section>
  );
}
