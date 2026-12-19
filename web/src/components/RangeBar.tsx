import { CONF_COLOR } from "./ConfidencePill";
import type { Confidence } from "../types";

const MAX = 30; // minutes shown on the bar
const pos = (m: number) => `${(Math.min(Math.max(m, 0), MAX) / MAX) * 100}%`;

export default function RangeBar({ p10, p50, p90, confidence }: { p10: number; p50: number; p90: number; confidence: Confidence }) {
  return (
    <div className="rangebar" role="img" aria-label={`Range ${p10} to ${p90} minutes, most likely ${p50}`}>
      <div className="rangebar-fill" style={{ left: pos(p10), width: `calc(${pos(p90)} - ${pos(p10)})`, background: CONF_COLOR[confidence] }} />
      <div className="rangebar-tick" style={{ left: pos(p50) }} />
      <span className="rangebar-scale">0</span><span className="rangebar-scale right">{MAX}+ min</span>
    </div>
  );
}
