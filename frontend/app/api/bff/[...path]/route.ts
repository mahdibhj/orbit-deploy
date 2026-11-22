import { cookies } from "next/headers";
import { NextResponse, type NextRequest } from "next/server";
import { BACKEND_URL, SESSION_COOKIE } from "@/lib/api/server";

/**
 * The browser's only door to the backend. It adds the session from the httpOnly cookie and relays the answer.
 * Only these prefixes are forwarded; anything else (the admin, the webhooks…) is not reachable through here.
 */
const ALLOWED = [
  "auth/", "team/", "activity/", "notifications/", "providers/", "servers/", "ssh-key/", "projects/", "environments/",
  "deployments/", "backups/", "storage/", "scaling/", "overview/", "launch/", "reference-syncs/",
];

// Same-origin only: a cross-site form cannot ride the cookie into a state-changing call.
function sameOrigin(request: NextRequest) {
  if (["GET", "HEAD"].includes(request.method)) return true;
  const origin = request.headers.get("origin");
  if (!origin) return false;
  const host = request.headers.get("x-forwarded-host") ?? request.headers.get("host");
  try {
    return new URL(origin).host === host;
  } catch {
    return false;
  }
}

async function relay(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  const joined = path.join("/");
  if (!ALLOWED.some((prefix) => `${joined}/`.startsWith(prefix))) {
    return NextResponse.json({ detail: "Not found.", code: "not_found" }, { status: 404 });
  }
  if (!sameOrigin(request)) {
    return NextResponse.json({ detail: "Cross-site request refused.", code: "csrf" }, { status: 403 });
  }
  const headers = new Headers();
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (token) headers.set("Authorization", `Session ${token}`);
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("Content-Type", contentType);
  const forwarded = request.headers.get("x-forwarded-for");
  if (forwarded) headers.set("X-Forwarded-For", forwarded);

  const url = `${BACKEND_URL}/api/v1/${joined}/${request.nextUrl.search}`;
  const body = ["GET", "HEAD"].includes(request.method) ? undefined : await request.arrayBuffer();
  const upstream = await fetch(url, { method: request.method, headers, body, cache: "no-store", redirect: "manual" });

  const response = new NextResponse(upstream.status === 204 ? null : upstream.body, { status: upstream.status });
  for (const key of ["content-type", "content-disposition"]) {
    const value = upstream.headers.get(key);
    if (value) response.headers.set(key, value);
  }
  response.headers.set("Cache-Control", "no-store");
  if (upstream.status === 401) response.cookies.delete(SESSION_COOKIE);
  return response;
}

export { relay as GET, relay as POST, relay as PUT, relay as PATCH, relay as DELETE };
