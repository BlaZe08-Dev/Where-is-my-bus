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
] as const;

export default function Layout() {
  const [meta, setMeta] = useState<Meta | null>(null);
  useEffect(() => {
    getMeta().then(setMeta, () => {
      // Keep UI clean when API is offline during standalone frontend preview
    });
  }, []);

  return (
    <div className="app-shell">
      <header className="topbar">
        <NavLink to="/" className="logo">
          BUSTRUTH
        </NavLink>
        <nav>
          {LINKS.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"}>
              {label}
            </NavLink>
          ))}
        </nav>
        <Link to="/login" className="btn-split">
          <span className="btn-split-icon">↗</span>
          <span className="btn-split-label">Sign In</span>
        </Link>
      </header>
      <DataModeBanner meta={meta} />
      <main>
        <Outlet context={meta} />
      </main>
    </div>
  );
}
