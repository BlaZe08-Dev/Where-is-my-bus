import { istTime } from "../format";

/** "Updated HH:MM:SS". Pass the response's generated_at, or the time it was fetched. */
export default function Updated({ at }: { at: string | Date }) {
  const t = typeof at === "string" ? istTime(at) : at.toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata" });
  return <span className="updated">Updated {t}</span>;
}
