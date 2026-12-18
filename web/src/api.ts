// All fetches go through here (web/CLAUDE.md). Shapes: src/types.ts ↔ docs/API.md.
import type { Meta } from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new ApiError(res.status, `${path} failed: ${res.status}`);
  return res.json() as Promise<T>;
}

export const getMeta = () => get<Meta>("/api/meta");
