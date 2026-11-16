"""The only authentication the API accepts: `Authorization: Session <opaque token>`.

The browser never holds it in JavaScript: the Next server keeps it in an httpOnly cookie and forwards it."""

from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication, get_authorization_header

from . import services

KEYWORD = b"session"


class SessionTokenAuthentication(BaseAuthentication):
    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if not parts or parts[0].lower() != KEYWORD:
            return None
        if len(parts) != 2:
            raise exceptions.AuthenticationFailed("Invalid session.", code="invalid_session")
        try:
            raw = parts[1].decode()
        except UnicodeError as exc:
            raise exceptions.AuthenticationFailed("Invalid session.", code="invalid_session") from exc
        session = services.resolve_session(raw)
        if session is None:
            raise exceptions.AuthenticationFailed("Your session has ended. Sign in again.", code="session_ended")
        return session.user, session

    def authenticate_header(self, request):
        return "Session"
