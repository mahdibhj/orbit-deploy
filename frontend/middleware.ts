import { NextResponse, type NextRequest } from "next/server";

/**
 * A fast first gate: without a session cookie, every page except the public ones goes to /login. The real check is
 * the backend's (the (app) layout asks it who you are on every navigation); this only avoids rendering for nothing.
 */
const PUBLIC = ["/login", "/setup", "/invite"];

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const hasSession = Boolean(request.cookies.get("orbit_session")?.value);
  if (!hasSession && !PUBLIC.some((p) => pathname === p || pathname.startsWith(`${p}/`))) {
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    url.search = pathname === "/" ? "" : `?next=${encodeURIComponent(pathname + request.nextUrl.search)}`;
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!api|_next|icon.svg|favicon.ico|.*\\.(?:png|svg|ico|webmanifest)$).*)"],
};
