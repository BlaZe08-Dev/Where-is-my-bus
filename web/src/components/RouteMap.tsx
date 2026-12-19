import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import * as maplibregl from "maplibre-gl";
import type { FeatureCollection } from "geojson";
import "maplibre-gl/dist/maplibre-gl.css";
import { BASEMAP } from "./mapStyle";
import type { RouteDetail } from "../types";

type FC = FeatureCollection;
const vehiclesFC = (d: RouteDetail): FC => ({
  type: "FeatureCollection",
  features: d.vehicles.map((v) => ({
    type: "Feature", geometry: { type: "Point", coordinates: [v.lon, v.lat] },
    properties: { label: `Bus ${v.vehicle_id} · last ping ${v.last_ping_age_s} s ago` },
  })),
});

export default function RouteMap({ detail }: { detail: RouteDetail }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const [ready, setReady] = useState(false);
  const [noMap, setNoMap] = useState(false);
  const navigate = useNavigate();
  const routeId = detail.route.route_id;

  // Shape and stops are static per route: build the map once per route.
  useEffect(() => {
    let m: maplibregl.Map;
    try {
      m = new maplibregl.Map({ container: el.current!, style: BASEMAP, center: [77.209, 28.6139], zoom: 11 });
    } catch {
      setNoMap(true); // no WebGL2 on this device: the rest of the page still works
      return;
    }
    map.current = m;
    m.on("load", () => {
      m.addSource("shape", { type: "geojson", data: { type: "Feature", geometry: detail.shape, properties: {} } });
      m.addLayer({ id: "shape", type: "line", source: "shape", paint: { "line-color": "#ddf6a6", "line-width": 4 } });
      m.addSource("stops", {
        type: "geojson",
        data: { type: "FeatureCollection", features: detail.stops.map((s) => ({
          type: "Feature", geometry: { type: "Point", coordinates: [s.lon, s.lat] }, properties: { id: s.stop_id, name: s.name },
        })) },
      });
      m.addLayer({ id: "stops", type: "circle", source: "stops",
        paint: { "circle-radius": 5, "circle-color": "#141814", "circle-stroke-color": "#ddf6a6", "circle-stroke-width": 2 } });
      m.addSource("vehicles", { type: "geojson", data: vehiclesFC(detail) });
      m.addLayer({ id: "vehicles", type: "circle", source: "vehicles",
        paint: { "circle-radius": 8, "circle-color": "#e5484d", "circle-stroke-color": "#141814", "circle-stroke-width": 2.5 } });
      const b = new maplibregl.LngLatBounds();
      detail.shape.coordinates.forEach((c) => b.extend(c));
      if (!b.isEmpty()) m.fitBounds(b, { padding: 30, duration: 0 });
      setReady(true);
    });
    const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
    const show = (layer: string) => (e: maplibregl.MapLayerMouseEvent) => {
      const f = e.features?.[0];
      if (!f) return;
      m.getCanvas().style.cursor = "pointer";
      const text = layer === "stops" ? `${f.properties.name} · tap for arrivals` : String(f.properties.label);
      popup.setLngLat(e.lngLat).setText(text).addTo(m);
    };
    for (const layer of ["stops", "vehicles"]) {
      m.on("mousemove", layer, show(layer));
      m.on("mouseleave", layer, () => { m.getCanvas().style.cursor = ""; popup.remove(); });
    }
    m.on("click", "vehicles", show("vehicles"));
    m.on("click", "stops", (e: maplibregl.MapLayerMouseEvent) => navigate(`/stops/${e.features![0].properties.id}`));
    return () => { setReady(false); m.remove(); };
  }, [routeId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Vehicles move: update on every 30 s refetch.
  useEffect(() => {
    if (ready) (map.current?.getSource("vehicles") as maplibregl.GeoJSONSource | undefined)?.setData(vehiclesFC(detail));
  }, [detail, ready]);

  if (noMap) return <div className="empty">The map needs WebGL, which this browser does not support.</div>;
  return <div ref={el} className="map" role="region" aria-label="Route map" />;
}
