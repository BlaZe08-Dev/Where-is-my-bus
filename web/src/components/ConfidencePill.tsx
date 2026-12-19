import type { Confidence } from "../types";

export const CONF_COLOR: Record<Confidence, string> = { high: "#1a7f37", medium: "#b26a00", low: "#c62828" };

export default function ConfidencePill({ c }: { c: Confidence }) {
  return <span className="pill" style={{ borderColor: CONF_COLOR[c], color: CONF_COLOR[c] }}>{c} confidence</span>;
}
