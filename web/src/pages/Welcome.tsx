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
