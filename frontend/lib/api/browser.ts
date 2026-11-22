"use client";

/** Errors as the backend words them: `detail` is always a sentence a person can read. */
export class RequestError extends Error {
  status: number;
  code?: string;
  fields?: Record<string, string[]>;

  constructor(status: number, detail: string, code?: string, fields?: Record<string, string[]>) {
    super(detail);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/bff/${path.replace(/^\/+/, "").replace(/\/+$/, "")}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  if (response.status === 401 && typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
  }
  if (response.status === 204 || response.status === 202) {
    const text = await response.text();
    return (text ? JSON.parse(text) : undefined) as T;
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new RequestError(response.status, data?.detail ?? "Something went wrong. Try again.", data?.code, data?.fields);
  }
  return data as T;
}

/** Splits `path?query` so the BFF can add the trailing slash Django expects before the query. */
function withQuery(path: string, query?: Record<string, string | number | undefined | null>) {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
  const qs = params.toString();
  return qs ? `${path.replace(/\/+$/, "")}?${qs}` : path;
}

export const api = {
  get: <T>(path: string, query?: Record<string, string | number | undefined | null>) => call<T>("GET", withQuery(path, query)),
  post: <T>(path: string, body: unknown = {}) => call<T>("POST", path, body),
  put: <T>(path: string, body: unknown) => call<T>("PUT", path, body),
  patch: <T>(path: string, body: unknown) => call<T>("PATCH", path, body),
  del: <T>(path: string, query?: Record<string, string>) => call<T>("DELETE", withQuery(path, query)),
};

export async function session(action: "login" | "setup" | "invite" | "logout", body: unknown = {}) {
  const response = await fetch(`/api/session/${action}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new RequestError(response.status, data?.detail ?? "Something went wrong.", data?.code, data?.fields);
  return data;
}
