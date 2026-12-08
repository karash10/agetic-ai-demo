export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
const TOKEN_KEY = "truvan_token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export const tokenStore = {
  get(): string | null {
    if (typeof window === "undefined") return null;
    return window.localStorage.getItem(TOKEN_KEY);
  },
  set(t: string) {
    window.localStorage.setItem(TOKEN_KEY, t);
  },
  clear() {
    window.localStorage.removeItem(TOKEN_KEY);
  },
};

let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(fn: (() => void) | null) {
  onUnauthorized = fn;
}

export function messageFromDetail(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((d) => {
      if (typeof d === "string") return d;
      if (d && typeof d === "object") {
        const o = d as { msg?: string; loc?: unknown[] };
        const loc = Array.isArray(o.loc) ? o.loc.filter((x) => x !== "body").join(".") : "";
        return loc ? `${loc}: ${o.msg ?? "invalid"}` : (o.msg ?? "invalid");
      }
      return String(d);
    });
    return parts.join("; ") || fallback;
  }
  return fallback;
}

type Opts = {
  method?: string;
  body?: unknown;
  form?: FormData;
  query?: Record<string, string | number | boolean | undefined>;
  auth?: boolean;
  signal?: AbortSignal;
};

export async function api<T>(path: string, opts: Opts = {}): Promise<T> {
  const { method = "GET", body, form, query, auth = true, signal } = opts;
  let url = API_URL + path;
  if (query) {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(query)) if (v !== undefined) qs.set(k, String(v));
    const s = qs.toString();
    if (s) url += (url.includes("?") ? "&" : "?") + s;
  }
  const headers: Record<string, string> = {};
  const token = tokenStore.get();
  if (token && auth) headers.Authorization = `Bearer ${token}`;
  let payload: BodyInit | undefined;
  if (form) payload = form;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  let res: Response;
  try {
    res = await fetch(url, { method, headers, body: payload, signal });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, "Cannot reach the server. Check that the API is running.");
  }
  if (res.status === 401 && auth) {
    onUnauthorized?.();
  }
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    const detail = data && typeof data === "object" ? (data as { detail?: unknown }).detail : data;
    throw new ApiError(res.status, messageFromDetail(detail, `Request failed (${res.status})`));
  }
  return data as T;
}
