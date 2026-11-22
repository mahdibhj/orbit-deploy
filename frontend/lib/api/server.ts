import { cookies } from "next/headers";

export const BACKEND_URL = process.env.BACKEND_INTERNAL_URL ?? "http://backend:8000";
export const SESSION_COOKIE = "orbit_session";
// Matches the backend's absolute session lifetime (ORBIT_SESSION_ABSOLUTE_DAYS); the backend stays the authority.
export const SESSION_MAX_AGE = 14 * 24 * 3600;

export class ApiError extends Error {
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

/**
 * The single way server code talks to the backend. The session token lives in an httpOnly cookie page JavaScript
 * never sees; it is forwarded as `Authorization: Session <token>` over the private network.
 */
export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (token) headers.set("Authorization", `Session ${token}`);
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await fetch(`${BACKEND_URL}${path}`, { ...options, headers, cache: "no-store" });
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data?.detail ?? "Request failed.", data?.code, data?.fields);
  return data as T;
}

export function sessionCookieOptions() {
  return {
    httpOnly: true,
    secure: process.env.COOKIE_SECURE === "true",
    sameSite: "lax" as const,
    path: "/",
    maxAge: SESSION_MAX_AGE,
  };
}
