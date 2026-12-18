import type { Meta } from "../types";

export default function SimBanner({ meta }: { meta: Meta | null }) {
  if (meta?.data_mode !== "simulated") return null;
  return (
    <div className="sim-banner" role="status">
      Simulated data. Numbers show how BusTruth works, not how Delhi's buses perform.
    </div>
  );
}
