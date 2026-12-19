import type { Label } from "./types";

export const LABEL_COLOR: Record<Label, string> = { Good: "#1a7f37", Fair: "#b26a00", Poor: "#c62828" };
export const labelFor = (idx: number): Label => (idx >= 80 ? "Good" : idx >= 60 ? "Fair" : "Poor");
export const pct = (r: number | null, digits = 0) => (r == null ? "—" : `${(r * 100).toFixed(digits)}%`);
export const mins = (s: number | null) => (s == null ? "—" : `${(s / 60).toFixed(1)} min`);
export const num = (n: number) => n.toLocaleString("en-IN");
/** "HH:MM:SS" straight from an IST ISO string, so it reads IST whatever the browser's zone. */
export const istTime = (iso: string) => iso.slice(11, 19);
export const rangeText = (a: { eta_min: number; p10_min: number; p90_min: number }) =>
  a.eta_min === 0 && a.p90_min <= 1 ? "arriving now" : `about ${a.eta_min} min (${a.p10_min}–${a.p90_min})`;
