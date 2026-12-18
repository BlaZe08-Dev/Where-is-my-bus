import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import Scorecards from "./pages/Scorecards";
import RouteDetail from "./pages/RouteDetail";
import StopEta from "./pages/StopEta";
import FeedHealth from "./pages/FeedHealth";
import Methodology from "./pages/Methodology";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Scorecards />} />
          <Route path="/routes/:routeId" element={<RouteDetail />} />
          <Route path="/stops" element={<StopEta />} />
          <Route path="/stops/:stopId" element={<StopEta />} />
          <Route path="/health" element={<FeedHealth />} />
          <Route path="/methodology" element={<Methodology />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </StrictMode>,
);
