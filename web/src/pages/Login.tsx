import { SignIn, SignUp, SignedIn, SignedOut, UserButton } from "@clerk/clerk-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAppAuth } from "../components/AuthGate";

export default function Login() {
  const { usingClerk, isSignedIn, signInDemo } = useAppAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const isSignUp = params.get("mode") === "signup";

  const handleDemoLogin = (e: React.FormEvent) => {
    e.preventDefault();
    signInDemo();
    navigate("/routes");
  };

  return (
    <section className="login-wrap">
      <div className="card login-card">
        <div className="login-head">
          <div>
            <Link to="/" className="login-back">← BACK TO WELCOME</Link>
            <h1 className="login-title">
              {isSignUp ? (
                <>
                  JOIN
                  <br />
                  BUSTRUTH!
                </>
              ) : (
                <>
                  WELCOME
                  <br />
                  BACK!
                </>
              )}
            </h1>
            <p className="muted small" style={{ margin: 0 }}>
              {isSignUp
                ? "Create your account to access Route Scorecards, Live Stop ETAs, and Feed Health."
                : "Sign in to access Route Scorecards, Live Stop ETAs, Feed Health, and Methodology."}
            </p>
          </div>
          <div className="login-avatar" aria-hidden="true">BT</div>
        </div>

        {!usingClerk ? (
          isSignedIn ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem", marginTop: "1.25rem" }}>
              <p style={{ margin: 0, fontWeight: 700 }}>You are signed in to BusTruth.</p>
              <Link to="/routes" className="btn-split lime" style={{ justifyContent: "center" }}>
                <span className="btn-split-icon">↗</span>
                <span className="btn-split-label">Open Route Scorecards</span>
              </Link>
            </div>
          ) : (
            <form onSubmit={handleDemoLogin} className="login-form">
              <label className="login-label" htmlFor="login-email">
                EMAIL OR PHONE
              </label>
              <input
                id="login-email"
                type="text"
                className="search"
                placeholder="commuter@delhi.in"
              />

              <label className="login-label" htmlFor="login-pass">
                PASSWORD
              </label>
              <input
                id="login-pass"
                type="password"
                className="search"
                placeholder="••••••••••••"
              />

              <button type="submit" className="btn-violet login-submit">
                {isSignUp ? "CREATE ACCOUNT →" : "SIGN IN →"}
              </button>

              <p className="muted small" style={{ textAlign: "center", margin: "0.5rem 0 0" }}>
                {isSignUp ? (
                  <>
                    Already have an account? <Link to="/login">Sign in</Link>
                  </>
                ) : (
                  <>
                    New here? <Link to="/login?mode=signup">Create account</Link>
                  </>
                )}
              </p>

              <p className="muted small" style={{ textAlign: "center", margin: "0.25rem 0 0" }}>
                Local preview mode (set <code>VITE_CLERK_PUBLISHABLE_KEY</code> for Clerk auth).
              </p>
            </form>
          )
        ) : (
          <div style={{ marginTop: "1.25rem" }}>
            <SignedOut>
              <div style={{ display: "flex", justifyContent: "center" }}>
                {isSignUp ? (
                  <SignUp
                    routing="hash"
                    fallbackRedirectUrl="/routes"
                    appearance={{
                      variables: {
                        colorPrimary: "#4e19f5",
                        colorTextOnPrimaryBackground: "#ffffff",
                        colorBackground: "#ffffff",
                        colorText: "#0d0d0d",
                        colorTextSecondary: "#555750",
                        colorInputBackground: "#f5f5ed",
                        colorInputText: "#0d0d0d",
                        borderRadius: "2px",
                      },
                    }}
                  />
                ) : (
                  <SignIn
                    routing="hash"
                    fallbackRedirectUrl="/routes"
                    appearance={{
                      variables: {
                        colorPrimary: "#4e19f5",
                        colorTextOnPrimaryBackground: "#ffffff",
                        colorBackground: "#ffffff",
                        colorText: "#0d0d0d",
                        colorTextSecondary: "#555750",
                        colorInputBackground: "#f5f5ed",
                        colorInputText: "#0d0d0d",
                        borderRadius: "2px",
                      },
                    }}
                  />
                )}
              </div>
            </SignedOut>
            <SignedIn>
              <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: "0.85rem" }}>
                <UserButton />
                <p style={{ margin: 0, fontWeight: 700 }}>You are signed in to BusTruth.</p>
                <Link to="/routes" className="btn-split lime">
                  <span className="btn-split-icon">↗</span>
                  <span className="btn-split-label">Open Route Scorecards</span>
                </Link>
              </div>
            </SignedIn>
          </div>
        )}
      </div>
    </section>
  );
}
