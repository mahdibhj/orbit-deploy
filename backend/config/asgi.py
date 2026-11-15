"""One ASGI entrypoint: the whole HTTP path unchanged, plus a websocket branch for the live views (deployment logs,
the activity feed). The websocket authenticates with the same session cookie the page carries (same origin)."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402

from apps.realtime.auth import SessionCookieAuthMiddleware  # noqa: E402
from apps.realtime.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(SessionCookieAuthMiddleware(URLRouter(websocket_urlpatterns))),
    }
)
