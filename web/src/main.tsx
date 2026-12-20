import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ClerkProvider } from "@clerk/clerk-react";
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
  <BrowserRouter>
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Welcome />} />
        <Route path="/welcome" element={<Welcome />} />
        <Route path="/routes" element={<Scorecards />} />
        <Route path="/routes/:routeId" element={<RouteDetail />} />
        <Route path="/stops" element={<StopEta />} />
        <Route path="/stops/:stopId" element={<StopEta />} />
        <Route path="/assistant" element={<Assistant />} />
        <Route path="/health" element={<FeedHealth />} />
        <Route path="/methodology" element={<Methodology />} />
        <Route path="/login" element={<Login />} />
      </Route>
    </Routes>
  </BrowserRouter>
);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {CLERK_KEY ? <ClerkProvider publishableKey={CLERK_KEY}>{router}</ClerkProvider> : router}
  </StrictMode>,
);
