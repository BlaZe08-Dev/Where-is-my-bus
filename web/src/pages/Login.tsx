import { SignIn, SignedIn, SignedOut, UserButton } from "@clerk/clerk-react";
import { Link } from "react-router-dom";

const CLERK_KEY = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY as string | undefined;

export default function Login() {
  return (
    <section className="welcome-hero" style={{ maxWidth: 440 }}>
      <div className="welcome-badge">
        <span className="logo-dot" />
        BusTruth · Rider Sign In
      </div>
      <h1>Sign in to BusTruth</h1>
      <p className="muted small" style={{ marginBottom: "1.25rem" }}>
        Sync your saved commute & reliability alerts across devices.
      </p>

      {!CLERK_KEY ? (
        <div className="card" style={{ textAlign: "left" }}>
          <p className="small" style={{ color: "var(--accent-lime)", fontWeight: 700, marginTop: 0 }}>
            CLERK SETUP REQUIRED
          </p>
          <p className="muted small">
            Add your Clerk publishable key to <code>.env</code> to enable authentication:
          </p>
          <pre>VITE_CLERK_PUBLISHABLE_KEY=pk_test_...</pre>
          <p className="small" style={{ marginBottom: 0 }}>
            <Link to="/stops">Continue to Live Map →</Link>
          </p>
        </div>
      ) : (
        <>
          <SignedOut>
            <div style={{ display: "flex", justifyContent: "center" }}>
              <SignIn
                routing="hash"
                fallbackRedirectUrl="/stops"
                appearance={{
                  variables: {
                    colorPrimary: "#ddf6a6",
                    colorTextOnPrimaryBackground: "#141814",
                    colorBackground: "#1c211c",
                    colorText: "#f4f7f2",
                    colorTextSecondary: "#9aa39b",
                    colorInputBackground: "#262c26",
                    colorInputText: "#f4f7f2",
                    borderRadius: "16px",
                  },
                }}
              />
            </div>
          </SignedOut>
          <SignedIn>
            <div className="card" style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: "0.85rem" }}>
              <UserButton />
              <p style={{ margin: 0, fontWeight: 600 }}>You are signed in to BusTruth.</p>
              <Link to="/stops" className="btn-lime" style={{ padding: "0.65rem 1.25rem", borderRadius: 999 }}>
                Go to Live Map & ETA
              </Link>
            </div>
          </SignedIn>
        </>
      )}

      <p className="muted small" style={{ marginTop: "1rem" }}>
        Secured by Clerk
      </p>
    </section>
  );
}
