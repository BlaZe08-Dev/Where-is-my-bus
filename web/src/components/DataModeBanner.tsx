import type { Meta } from "../types";

export default function DataModeBanner({ meta }: { meta: Meta | null }) {
  if (!meta) return null;
  if (meta.data_mode === "live")
    return <div className="mode-banner live" role="status">Live data from Delhi OTD.</div>;
  return (
    <div className="mode-banner" role="status">
      Simulated data. Numbers show how BusTruth works, not how Delhi's buses perform.
    </div>
  );
}
