import { LABEL_COLOR } from "../format";
import type { Label } from "../types";

export default function ScoreBadge({ index, label, lowSample }: { index: number | null; label: Label | null; lowSample?: boolean }) {
  if (index == null || label == null) return <span className="badge badge-none">No score</span>;
  return (
    <span className={`badge${lowSample ? " badge-low" : ""}`} style={{ background: lowSample ? "#888" : LABEL_COLOR[label] }}>
      {index.toFixed(1)} {label}{lowSample && " · not enough data"}
    </span>
  );
}
