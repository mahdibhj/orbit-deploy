"""Deployment settings. Refuses to start on the configurations that silently make the security model pointless.

TLS terminates at Traefik, so Django sees plain HTTP: `SECURE_PROXY_SSL_HEADER` tells it the browser hop was HTTPS.
"""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import FRONTEND_URL, PUBLIC_URL, env

DEBUG = False

ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("ALLOWED_HOSTS is empty: set it to Orbit's domain (and `backend`), comma-separated.")

if FRONTEND_URL == "*":
    raise ImproperlyConfigured("FRONTEND_URL is '*': set it to Orbit's own https origin.")

if not PUBLIC_URL.startswith("https://"):
    raise ImproperlyConfigured(
        "PUBLIC_URL must be an https:// address: Git providers send webhook secrets to it and servers call it."
    )

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Traefik redirects at the edge; Django's own redirect would also catch the Next server's internal calls.
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=False)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in FRONTEND_URL.split(",") if origin.strip()]
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# Demo servers are harmless but confusing next to real ones; a deployment opts in explicitly.
ORBIT_ALLOW_DEMO = env.bool("ORBIT_ALLOW_DEMO", default=False)
