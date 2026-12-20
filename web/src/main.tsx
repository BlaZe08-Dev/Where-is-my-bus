import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ClerkProvider } from "@clerk/clerk-react";
import { AuthProvider, RequireAuth } from "./components/AuthGate";
import Layout from "./components/Layout";
import Scorecards from "./pages/Scorecards";
import RouteDetail from "./pages/RouteDetail";
import StopEta from "./pages/StopEta";
import FeedHealth from "./pages/FeedHealth";
import Methodology from "./pages/Methodology";
import Welcome from "./pages/Welcome";
import Assistant from "./pages/Assistant";
import Login from "./pages/Login";
import "./styles.css";

const CLERK_KEY = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY as string | undefined;

const router = (
  <AuthProvider>
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          {/* Public landing & auth pages */}
          <Route path="/" element={<Welcome />} />
          <Route path="/welcome" element={<Welcome />} />
          <Route path="/login" element={<Login />} />

          {/* Protected pages (visible only after login) */}
          <Route path="/routes" element={<RequireAuth><Scorecards /></RequireAuth>} />
          <Route path="/routes/:routeId" element={<RequireAuth><RouteDetail /></RequireAuth>} />
          <Route path="/stops" element={<RequireAuth><StopEta /></RequireAuth>} />
          <Route path="/stops/:stopId" element={<RequireAuth><StopEta /></RequireAuth>} />
          <Route path="/assistant" element={<RequireAuth><Assistant /></RequireAuth>} />
          <Route path="/health" element={<RequireAuth><FeedHealth /></RequireAuth>} />
          <Route path="/methodology" element={<RequireAuth><Methodology /></RequireAuth>} />
        </Route>
      </Routes>
    </BrowserRouter>
  </AuthProvider>
);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {CLERK_KEY ? <ClerkProvider publishableKey={CLERK_KEY}>{router}</ClerkProvider> : router}
  </StrictMode>,
);
