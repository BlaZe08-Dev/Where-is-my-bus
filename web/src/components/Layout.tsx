import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { UserButton } from "@clerk/clerk-react";
import { getMeta } from "../api";
import type { Meta } from "../types";
import { useAppAuth } from "./AuthGate";
import DataModeBanner from "./DataModeBanner";

const AUTH_LINKS = [
  ["/routes", "Routes"],
  ["/stops", "Map & ETA"],
  ["/assistant", "Assistant"],
  ["/health", "Feed health"],
  ["/methodology", "Methodology"],
] as const;

export default function Layout() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const { isSignedIn, usingClerk, signOutDemo } = useAppAuth();
  const navigate = useNavigate();

  useEffect(() => {
    getMeta().then(setMeta, () => {
      // Keep UI clean when API is offline during standalone frontend preview
    });
  }, []);

  const handleDemoSignOut = () => {
    signOutDemo();
    navigate("/");
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <NavLink to="/" className="logo">
          BUSTRUTH
        </NavLink>

        {isSignedIn && (
          <nav className="topbar-nav" aria-label="Main navigation">
            {AUTH_LINKS.map(([to, label]) => (
              <NavLink key={to} to={to}>
                {label}
              </NavLink>
            ))}
          </nav>
        )}

        <div className="topbar-actions">
          {isSignedIn ? (
            usingClerk ? (
              <UserButton />
            ) : (
              <button type="button" className="btn-split" onClick={handleDemoSignOut}>
                <span className="btn-split-icon dark">→</span>
                <span className="btn-split-label">Sign Out</span>
              </button>
            )
          ) : (
            <Link to="/login" className="btn-split">
              <span className="btn-split-icon">↗</span>
              <span className="btn-split-label">Sign In</span>
            </Link>
          )}
        </div>
      </header>
      {isSignedIn && <DataModeBanner meta={meta} />}
      <main>
        <Outlet context={meta} />
      </main>
    </div>
  );
}
