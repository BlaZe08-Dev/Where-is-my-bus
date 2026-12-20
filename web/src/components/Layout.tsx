import { useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { getMeta } from "../api";
import type { Meta } from "../types";
import DataModeBanner from "./DataModeBanner";

const LINKS = [
  ["/", "Welcome"],
  ["/routes", "Routes"],
  ["/stops", "Map & ETA"],
  ["/assistant", "Assistant"],
  ["/health", "Feed health"],
  ["/methodology", "Methodology"],
  ["/login", "Sign in"],
] as const;

export default function Layout() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);
  useEffect(() => {
    getMeta().then(setMeta, (e: Error) => setMetaError(e.message));
  }, []);

  return (
    <>
      <header className="topbar">
        <NavLink to="/" className="logo">
          <span className="logo-dot" />
          BUSTRUTH
        </NavLink>
        <nav>
          {LINKS.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"}>
              {label}
            </NavLink>
          ))}
        </nav>
        <Link to="/stops" className="btn-split">
          <span className="btn-split-icon">↗</span>
          <span className="btn-split-label">Check Stop ETA</span>
        </Link>
      </header>
      <DataModeBanner meta={meta} />
      {metaError && <div className="error-box">Could not reach the API: {metaError}</div>}
      <main>
        <Outlet context={meta} />
      </main>
      <footer>
        Data: {meta?.data_mode === "live" ? "Delhi OTD live feed" : "synthetic network, seed 42"} ·{" "}
        <NavLink to="/methodology">Methodology</NavLink>
      </footer>
    </>
  );
}
