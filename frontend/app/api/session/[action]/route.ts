import { cookies } from "next/headers";
import { NextResponse, type NextRequest } from "next/server";
import { BACKEND_URL, SESSION_COOKIE, sessionCookieOptions } from "@/lib/api/server";

/**
 * Sign-in, first setup, invitation and sign-out. The backend answers with a session token; it goes straight into
 * an httpOnly cookie and never reaches page JavaScript.
 */
const ENDPOINTS: Record<string, string> = { login: "auth/login/", setup: "auth/setup/", invite: "auth/invite/" };

export async function POST(request: NextRequest, { params }: { params: Promise<{ action: string }> }) {
  const { action } = await params;
  const jar = await cookies();

  if (action === "logout") {
    const token = jar.get(SESSION_COOKIE)?.value;
    if (token) {
      await fetch(`${BACKEND_URL}/api/v1/auth/logout/`, { method: "POST", headers: { Authorization: `Session ${token}` } }).catch(() => null);
    }
    const response = NextResponse.json({ ok: true });
    response.cookies.delete(SESSION_COOKIE);
    return response;
  }

  const endpoint = ENDPOINTS[action];
  if (!endpoint) return NextResponse.json({ detail: "Not found." }, { status: 404 });
  const headers = new Headers({ "Content-Type": "application/json" });
  const forwarded = request.headers.get("x-forwarded-for");
  if (forwarded) headers.set("X-Forwarded-For", forwarded);
  const upstream = await fetch(`${BACKEND_URL}/api/v1/${endpoint}`, {
    method: "POST",
    headers,
    body: JSON.stringify(await request.json().catch(() => ({}))),
    cache: "no-store",
  });
  const data = await upstream.json().catch(() => ({}));
  if (!upstream.ok) return NextResponse.json(data, { status: upstream.status });

  const response = NextResponse.json({ user: data.user });
  response.cookies.set(SESSION_COOKIE, data.token, sessionCookieOptions());
  return response;
}
