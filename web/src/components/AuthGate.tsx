import { createContext, useContext, useState, type ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { useAuth as useClerkAuth } from "@clerk/clerk-react";

const CLERK_KEY = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY as string | undefined;
const DEMO_KEY = "bustruth_demo_signed_in";

interface AuthState {
  isSignedIn: boolean;
  isLoaded: boolean;
  signInDemo: () => void;
  signOutDemo: () => void;
  usingClerk: boolean;
}

const AuthContext = createContext<AuthState>({
  isSignedIn: false,
  isLoaded: true,
  signInDemo: () => {},
  signOutDemo: () => {},
  usingClerk: false,
});

function ClerkAuthBridge({ children }: { children: ReactNode }) {
  const { isSignedIn, isLoaded } = useClerkAuth();
  return (
    <AuthContext.Provider
      value={{
        isSignedIn: Boolean(isSignedIn),
        isLoaded,
        signInDemo: () => {},
        signOutDemo: () => {},
        usingClerk: true,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

function DemoAuthBridge({ children }: { children: ReactNode }) {
  const [signedIn, setSignedIn] = useState(() => localStorage.getItem(DEMO_KEY) === "1");
  const signInDemo = () => {
    localStorage.setItem(DEMO_KEY, "1");
    setSignedIn(true);
  };
  const signOutDemo = () => {
    localStorage.removeItem(DEMO_KEY);
    setSignedIn(false);
  };
  return (
    <AuthContext.Provider
      value={{
        isSignedIn: signedIn,
        isLoaded: true,
        signInDemo,
        signOutDemo,
        usingClerk: false,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function AuthProvider({ children }: { children: ReactNode }) {
  return CLERK_KEY ? <ClerkAuthBridge>{children}</ClerkAuthBridge> : <DemoAuthBridge>{children}</DemoAuthBridge>;
}

export function useAppAuth() {
  return useContext(AuthContext);
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { isSignedIn, isLoaded } = useAppAuth();
  if (!isLoaded) return null;
  if (!isSignedIn) return <Navigate to="/login" replace />;
  return <>{children}</>;
}
