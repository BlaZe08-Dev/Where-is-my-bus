import { Link, useOutletContext } from "react-router-dom";
import { useAppAuth } from "../components/AuthGate";
import type { Meta } from "../types";
import "../landing.css";

const FEATURES = [
  {
    num: "01",
    tag: "ETA RANGES",
    tone: "lime",
    title: "About 6 min (4–9)",
    desc: "Real p10–p90 arrival window from historical segments, never a fake single minute.",
  },
  {
    num: "02",
    tag: "RELIABILITY",
    tone: "ink",
    title: "0–100 Route Scores",
    desc: "Graded on extra wait, bunching, ghost windows, and ping gaps—with sample size.",
  },
  {
    num: "03",
    tag: "FEED INTEGRITY",
    tone: "violet",
    title: "Catch Silent Feeds",
    desc: "Flags duplicate snapshots, stale pings, and dead trackers before you miss the bus.",
  },
] as const;

export default function Welcome() {
  const meta = useOutletContext<Meta | null>();
  const { isSignedIn } = useAppAuth();

  return (
    <div className="fit-landing">
      {/* Row 1: Crisp Hero + Blueprint Violet Bus Stage */}
      <section className="fit-hero">
        <div>
          <div className="fit-eyebrow">
            <span className="fit-pulse" aria-hidden="true" />
            {meta
              ? `${meta.city_name.toUpperCase()} · ${meta.n_routes} ROUTES TRACKED`
              : "HONEST. REALTIME. VERIFIED."}
          </div>

          <h1 className="fit-title">
            YOUR BUS.
            <br />
            <span className="fit-title-highlight">YOUR TRUTH.</span>
          </h1>

          <div className="fit-sub-rule">
            <p className="fit-sub">
              Tracking apps tell you when the bus will come. BusTruth scores every route and shows
              arrival times as an honest range.
            </p>
          </div>
        </div>

        <div className="fit-stage-box" aria-label="Animated BusTruth city bus">
          <div className="fit-stage-meta">
            <span className="fit-stage-badge">
              <i />
              LIVE AUDIT · 12 ROUTES
            </span>
            <span>DELHI · 28.52°N · 77.21°E</span>
          </div>

          <div className="fit-speed-lines" aria-hidden="true">
            <div className="fit-speed-line l1" />
            <div className="fit-speed-line l2" />
            <div className="fit-speed-line l3" />
          </div>

          <div className="fit-bus-track">
            <div className="fit-bus">
              <div className="fit-bus-windows">
                <div className="fit-win" />
                <div className="fit-win" />
                <div className="fit-win" />
                <div className="fit-win" />
                <div className="fit-win front" aria-hidden="true">
                  <svg viewBox="0 0 64 56" fill="none">
                    <path
                      d="M12 56C12 43 20 35 30 35C40 35 46 43 46 56"
                      fill="#4e19f5"
                      stroke="#0d0d0d"
                      strokeWidth="3"
                    />
                    <circle cx="29" cy="23" r="9.5" fill="#0d0d0d" />
                    <path
                      d="M19 20C19 13.5 23.5 10 29.5 10C35.5 10 39 13.5 39 20Z"
                      fill="#0d0d0d"
                    />
                    <path d="M35 19H44" stroke="#0d0d0d" strokeWidth="3.5" strokeLinecap="round" />
                    <path d="M56 56L48 39" stroke="#0d0d0d" strokeWidth="3.5" strokeLinecap="round" />
                    <path d="M43 43L53 35" stroke="#0d0d0d" strokeWidth="3.5" strokeLinecap="round" />
                  </svg>
                </div>
              </div>
              <div className="fit-bus-livery">
                <span className="fit-bus-brand">BUSTRUTH · ROUTE 867</span>
                <span className="fit-bus-chip">ABOUT 6 MIN (4–9)</span>
              </div>
              <div className="fit-wheel rear" />
              <div className="fit-wheel front" />
            </div>
            <div className="fit-road-line" aria-hidden="true" />
          </div>

          <span className="fit-corner bl" aria-hidden="true">+</span>
          <span className="fit-corner br" aria-hidden="true">+</span>
        </div>
      </section>

      {/* Row 2: 2-Column Editorial Split (Dark Telemetry Board + White 3-Row Feature Index) */}
      <section className="fit-split-board" aria-label="BusTruth benchmarks and capabilities">
        <article className="fit-ledger">
          <div className="fit-ledger-head">
            <span className="fit-tile-tag">
              <span className="dot" aria-hidden="true" />
              VERIFIED BACK-TEST BENCHMARKS
            </span>
            <span className="fit-ledger-sub">HOLD-OUT SET</span>
          </div>

          <div className="fit-metrics">
            <div className="fit-metric-cell">
              <div className="fit-m-val">73.9%</div>
              <div className="fit-m-lbl">COVERAGE</div>
              <div className="fit-m-note">n = 9,651</div>
            </div>
            <div className="fit-metric-cell">
              <div className="fit-m-val">55.3 s</div>
              <div className="fit-m-lbl">BUSTRUTH MAE</div>
              <div className="fit-m-note">vs 113.7 s naive</div>
            </div>
            <div className="fit-metric-cell">
              <div className="fit-m-val">1.40M</div>
              <div className="fit-m-lbl">PINGS</div>
              <div className="fit-m-note">7-day log</div>
            </div>
          </div>
        </article>

        <div className="fit-index" role="list">
          {FEATURES.map((f) => (
            <article key={f.num} className="fit-index-row" role="listitem">
              <div className="fit-index-left">
                <span className="fit-index-num">{f.num}</span>
                <span className={`fit-index-tag ${f.tone}`}>{f.tag}</span>
              </div>
              <div className="fit-index-body">
                <h3>{f.title}</h3>
                <p>{f.desc}</p>
              </div>
            </article>
          ))}
        </div>
      </section>

      {/* Row 3: Lime Closing CTA Band */}
      <section className="fit-cta">
        <div>
          <h2>READY TO CHECK YOUR ROUTE?</h2>
          <p>Sign up to unlock all live auditing tools and stop ETAs.</p>
        </div>
        <div className="fit-cta-btns">
          {isSignedIn ? (
            <Link to="/routes" className="btn-split">
              <span className="btn-split-icon">↗</span>
              <span className="btn-split-label">Open Dashboard</span>
            </Link>
          ) : (
            <>
              <Link to="/login?mode=signup" className="btn-split">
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
      </section>
    </div>
  );
}
