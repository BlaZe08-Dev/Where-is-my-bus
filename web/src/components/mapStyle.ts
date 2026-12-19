import { setWorkerUrl, type StyleSpecification } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";

// maplibre-gl v6 finds its worker relative to its own module, which bundling breaks: point at it.
setWorkerUrl(workerUrl);

export const BASEMAP: StyleSpecification = {
  version: 8,
  sources: {
    osm: {
      type: "raster",
      tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
      tileSize: 256,
      maxzoom: 19,
      attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>',
    },
  },
  // Tiles that fail to load just leave the plain page background; MapLibre only logs to the console.
  layers: [{ id: "osm", type: "raster", source: "osm" }],
};
