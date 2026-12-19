import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { RouteDetail } from "../types";

export default function HeadwayHistogram({ hist }: { hist: RouteDetail["headway_histogram"] }) {
  const w = hist.bin_width_s / 60;
  const data = hist.bins.map((b) => ({ x: b.start_s / 60 + w / 2, from: b.start_s / 60, count: b.count }));
  const last = data.length ? data[data.length - 1].from : 0;
  return (
    <figure className="chart">
      <div style={{ height: 220 }}>
        <ResponsiveContainer>
          <BarChart data={data} margin={{ top: 22, right: 10, left: 0, bottom: 10 }} barCategoryGap={1}>
            <CartesianGrid stroke="#eee" vertical={false} />
            <XAxis dataKey="x" type="number" domain={[0, last + w]} fontSize={11} tickFormatter={(v: number) => `${Math.round(v)}`}
              label={{ value: "Gap between buses (min)", position: "insideBottom", offset: -5, fontSize: 11 }} />
            <YAxis fontSize={11} width={44} />
            <Tooltip labelFormatter={(_, p) => {
              const d = p?.[0]?.payload as { from: number } | undefined;
              return d ? (d.from === last ? `${d.from}+ min` : `${d.from}–${d.from + w} min`) : "";
            }} />
            <Bar dataKey="count" name="Gaps" fill="#0b5cad" isAnimationActive={false} />
            {hist.sched_headway_s != null && (
              <ReferenceLine x={hist.sched_headway_s / 60} stroke="#c62828" strokeWidth={2}
                label={{ value: `Timetable ${(hist.sched_headway_s / 60).toFixed(0)} min`, position: "top", fontSize: 11, fill: "#c62828" }} />
            )}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="muted small">Bars left of the line = buses closer together than planned (bunching). The last bar includes all longer gaps.</figcaption>
    </figure>
  );
}
