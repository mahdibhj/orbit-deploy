"""Test profile: no Postgres, no Redis, no network, no cloud, no SSH. Every server is a demo (simulated) server."""

import os

from cryptography.fernet import Fernet

# Set before base.py runs its boot-time validation, so the suite needs no .env (CI included).
os.environ["API_SECRET_KEY"] = "test-secret-key-test-secret-key-test-secret-key"
os.environ["FERNET_KEY"] = Fernet.generate_key().decode()

from .base import *  # noqa: E402,F401,F403

SECRET_KEY = os.environ["API_SECRET_KEY"]
FERNET_KEY = os.environ["FERNET_KEY"]
DEBUG = False
ALLOWED_HOSTS = ["*"]

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = []

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
ORBIT_SIMULATION_DELAY = 0  # the demo executor sleeps between lines to look alive; tests do not wait

REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_CLASSES": (),
}
