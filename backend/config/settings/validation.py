"""Startup validation of the two secrets the security model rests on.

`SECRET_KEY` signs Django's own tokens; `FERNET_KEY` encrypts every provider token, SSH key and environment variable at
rest. Both failures are silent by nature (the app boots and looks healthy), so they are checked at import time and
refuse the boot. No value is ever included in an exception message.
"""

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured

PLACEHOLDER_SECRET_KEYS = frozenset({"your-secret-key-here", "django-insecure-change-me", "change-me", "changeme", "secret"})
PLACEHOLDER_FERNET_KEYS = frozenset({"change-me-generate-a-real-fernet-key"})
MIN_SECRET_KEY_LENGTH = 32

_GENERATE_SECRET_KEY = (
    'python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"'
)
_GENERATE_FERNET_KEY = 'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'


def validate_secret_key(value):
    if not value:
        raise ImproperlyConfigured(f"API_SECRET_KEY is not set.\nGenerate one with:\n  {_GENERATE_SECRET_KEY}")
    if value in PLACEHOLDER_SECRET_KEYS or value.startswith("django-insecure-") or value.startswith("REPLACE_"):
        raise ImproperlyConfigured(f"API_SECRET_KEY is still an example value.\nGenerate a real one with:\n  {_GENERATE_SECRET_KEY}")
    if len(value) < MIN_SECRET_KEY_LENGTH:
        raise ImproperlyConfigured(
            f"API_SECRET_KEY is shorter than {MIN_SECRET_KEY_LENGTH} characters (a truncated paste?).\n"
            f"Generate one with:\n  {_GENERATE_SECRET_KEY}"
        )
    return value


def validate_fernet_key(value):
    if not value or value in PLACEHOLDER_FERNET_KEYS or value.startswith("REPLACE_"):
        raise ImproperlyConfigured(
            "FERNET_KEY is not set or is an example value. It encrypts every provider token, SSH key and environment "
            f"variable Orbit stores.\nGenerate one with:\n  {_GENERATE_FERNET_KEY}"
        )
    try:
        Fernet(value)
    except (ValueError, TypeError) as exc:
        raise ImproperlyConfigured(
            f"FERNET_KEY is not a valid Fernet key (32 url-safe base64-encoded bytes).\nGenerate one with:\n  {_GENERATE_FERNET_KEY}"
        ) from exc
    return value
