import { useEffect, useRef, useState } from "react";
import * as maplibregl from "maplibre-gl";
import type { FeatureCollection } from "geojson";
import "maplibre-gl/dist/maplibre-gl.css";
import { BASEMAP } from "./mapStyle";
import type { NearbyStops } from "../types";

interface Props { result: NearbyStops; onStop: (id: string) => void; onPick: (lat: number, lon: number) => void; }

export default function NearbyMap({ result, onStop, onPick }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const [ready, setReady] = useState(false);
  const [noMap, setNoMap] = useState(false);
  const cb = useRef({ onStop, onPick });
  cb.current = { onStop, onPick };

  useEffect(() => {
    let m: maplibregl.Map;
    try {
      m = new maplibregl.Map({ container: el.current!, style: BASEMAP, center: [result.center.lon, result.center.lat], zoom: 14 });
    } catch {
      setNoMap(true); // no WebGL2 on this device: the rest of the page still works
      return;
    }
    map.current = m;
    m.on("load", () => {
      const empty: FeatureCollection = { type: "FeatureCollection", features: [] };
      m.addSource("center", { type: "geojson", data: empty });
      m.addLayer({ id: "center", type: "circle", source: "center",
        paint: { "circle-radius": 7, "circle-color": "#ddf6a6", "circle-stroke-color": "#141814", "circle-stroke-width": 3 } });
      m.addSource("stops", { type: "geojson", data: empty });
      m.addLayer({ id: "stops", type: "circle", source: "stops",
        paint: { "circle-radius": 7, "circle-color": "#141814", "circle-stroke-color": "#e5484d", "circle-stroke-width": 3 } });
      setReady(true);
    });
    m.on("click", (e: maplibregl.MapMouseEvent) => {
      const hit = m.queryRenderedFeatures(e.point, { layers: ["stops"] })[0];
      if (hit) cb.current.onStop(String(hit.properties.id));
      else cb.current.onPick(e.lngLat.lat, e.lngLat.lng);
    });
    m.on("mouseenter", "stops", () => { m.getCanvas().style.cursor = "pointer"; });
    m.on("mouseleave", "stops", () => { m.getCanvas().style.cursor = ""; });
    return () => { setReady(false); m.remove(); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const m = map.current;
    if (!ready || !m) return;
    const c: [number, number] = [result.center.lon, result.center.lat];
    (m.getSource("center") as maplibregl.GeoJSONSource).setData({ type: "Feature", geometry: { type: "Point", coordinates: c }, properties: {} });
    (m.getSource("stops") as maplibregl.GeoJSONSource).setData({
      type: "FeatureCollection",
      features: result.stops.map((s) => ({ type: "Feature", geometry: { type: "Point", coordinates: [s.lon, s.lat] }, properties: { id: s.stop_id } })),
    });
    const b = new maplibregl.LngLatBounds(c, c);
    result.stops.forEach((s) => b.extend([s.lon, s.lat]));
    m.fitBounds(b, { padding: 40, maxZoom: 15, duration: 300 });
  }, [result, ready]);

  if (noMap) return <div className="empty">The map needs WebGL, which this browser does not support.</div>;
  return <div ref={el} className="map map-small" role="region" aria-label="Map of nearby stops. Tap a stop to open it, or tap elsewhere to search there." />;
}
