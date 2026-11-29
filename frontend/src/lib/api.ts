const BASE = import.meta.env.VITE_API_URL ?? "";
const TOKEN_KEY = "terragrid.token";

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  constructor(public status: number, message: string, public details?: string[]) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = tokenStore.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");

  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (res.status === 401 && token) {
    tokenStore.clear();
    window.dispatchEvent(new Event("terragrid:logout"));
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = body.detail;
    if (typeof detail === "string") throw new ApiError(res.status, detail);
    if (detail?.message) throw new ApiError(res.status, detail.message, detail.errors);
    if (Array.isArray(detail)) throw new ApiError(res.status, detail.map((d: { msg: string }) => d.msg).join("; "));
    throw new ApiError(res.status, `Request failed (${res.status})`);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const post = <T>(path: string, body: unknown) => api<T>(path, { method: "POST", body: JSON.stringify(body) });

/** Fire-and-forget product analytics event. */
export function track(event: string, properties: Record<string, unknown> = {}) {
  if (!tokenStore.get()) return;
  post("/api/analytics/events", { event, properties }).catch(() => undefined);
}

export interface Region { id: number; name: string; country: string; lat: number; lng: number; population: number }
export interface Metric { metric: string; category: string; unit: string; min_year: number; max_year: number }
export interface MapValue { region_id: number; name: string; lat: number; lng: number; value: number; unit: string }
export interface TrendPoint { region_id: number; name: string; year: number; value: number; unit: string }
export interface CompareRow { region_id: number; name: string; metric: string; category: string; value: number; unit: string }
export interface Me {
  id: number; email: string; full_name: string; org_id: number; org_name: string;
  role: "owner" | "admin" | "analyst" | "viewer";
  organizations: { id: number; name: string; role: string }[];
}

export const label = (metric: string) => metric.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

export const fmt = (v: number) =>
  Math.abs(v) >= 1000 ? v.toLocaleString(undefined, { maximumFractionDigits: 0 }) : v.toLocaleString(undefined, { maximumFractionDigits: 1 });

export function downloadCsv(filename: string, rows: Record<string, unknown>[]) {
  if (!rows.length) return;
  const cols = Object.keys(rows[0]);
  const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const csv = [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}
