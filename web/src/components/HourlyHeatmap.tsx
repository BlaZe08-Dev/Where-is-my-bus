import { LABEL_COLOR, labelFor, mins } from "../format";
import type { HourCell, RouteHourly } from "../types";

const HOURS = Array.from({ length: 16 }, (_, i) => i + 6);

export default function HourlyHeatmap({ hourly }: { hourly: RouteHourly }) {
  const rows: [string, HourCell[] | undefined][] = [["Weekday", hourly.day_types.weekday], ["Weekend", hourly.day_types.weekend]];
  return (
    <div className="heatmap-wrap">
      <div className="heatmap">
        <span />
        {HOURS.map((h) => <span key={h} className="hm-hour">{h}</span>)}
        {rows.map(([name, cells]) => [
          <span key={name} className="hm-row">{name}</span>,
          ...HOURS.map((h) => {
            const c = cells?.find((x) => x.hour === h);
            const idx = c?.reliability_index;
            const title = idx == null
              ? `${name} ${h}:00 — no data`
              : `${name} ${h}:00 — reliability ${idx.toFixed(1)} (${labelFor(idx)}), extra wait (EWT) ${mins(c!.ewt_s)}, n = ${c!.n_headways} gaps`;
            return (
              <span key={name + h} className="hm-cell" title={title} aria-label={title}
                style={{ background: idx == null ? "#ddd" : LABEL_COLOR[labelFor(idx)] }}>
                {idx == null ? "" : Math.round(idx)}
              </span>
            );
          }),
        ])}
      </div>
      <p className="muted small">Hour of day (IST). Green Good ≥ 80 · amber Fair 60–79 · red Poor &lt; 60 · grey no data. Hover or tap a cell for details.</p>
    </div>
  );
}
