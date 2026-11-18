"""WebSocket authentication: the proxy serves the page and `/ws/*` from one origin, so the browser attaches the same
httpOnly session cookie to the handshake and no second mechanism is needed."""

from http.cookies import SimpleCookie

from channels.db import database_sync_to_async
from django.conf import settings
from django.contrib.auth.models import AnonymousUser

from apps.accounts.services import resolve_session


@database_sync_to_async
def _user_for(raw):
    session = resolve_session(raw)
    return session.user if session else AnonymousUser()


class SessionCookieAuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        raw = ""
        for name, value in scope.get("headers", []):
            if name == b"cookie":
                cookie = SimpleCookie()
                cookie.load(value.decode("latin-1"))
                if settings.ORBIT_SESSION_COOKIE in cookie:
                    raw = cookie[settings.ORBIT_SESSION_COOKIE].value
        scope["user"] = await _user_for(raw)
        return await self.app(scope, receive, send)
