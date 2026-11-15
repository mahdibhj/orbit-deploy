"""Base Django settings, shared by every profile.

Read from the environment (django-environ), never from a checked-in file, and never with a usable default for anything
secret. `development.py`, `production.py`, `local.py` and `test.py` differ only in what they relax or enforce.
"""

from datetime import timedelta
from pathlib import Path

import environ

from .validation import validate_fernet_key, validate_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
# The repo-root .env, one level above backend/. Present for local runs, absent in the container (compose injects it).
env_file = BASE_DIR.parent / ".env"
if env_file.exists():
    environ.Env.read_env(str(env_file))

SECRET_KEY = validate_secret_key(env("API_SECRET_KEY", default=""))
FERNET_KEY = validate_fernet_key(env("FERNET_KEY", default=""))

DEBUG = False
ALLOWED_HOSTS = []

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "corsheaders",
    "channels",
    "apps.accounts",
    "apps.audit",
    "apps.realtime",
    "apps.notifications",
    "apps.providers",
    "apps.servers",
    "apps.projects",
    "apps.deployments",
    "apps.backups",
    "apps.refdata",
    "apps.scaling",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
EXPOSE_API_DOCS = env.bool("EXPOSE_API_DOCS", default=False)

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
# HTTP (Django) and WebSocket (Channels: live deployment logs) through one ASGI app.
ASGI_APPLICATION = "config.asgi.application"

CHANNELS_REDIS_URL = env("CHANNELS_REDIS_URL", default="redis://localhost:6379/2")
CHANNEL_LAYERS = {"default": {"BACKEND": "channels_redis.core.RedisChannelLayer", "CONFIG": {"hosts": [CHANNELS_REDIS_URL]}}}

DATABASES = {"default": env.db("DATABASE_URL", default="sqlite:///" + str(BASE_DIR / "db.sqlite3"))}

AUTH_USER_MODEL = "accounts.User"

# Not an optimisation cache: throttling history and the per-environment deploy locks live here. A per-process cache
# would let two workers deploy the same environment at once.
CACHE_URL = env("CACHE_URL", default="redis://localhost:6379/3")
CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": CACHE_URL}}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

FRONTEND_URL = env("FRONTEND_URL", default="*")
if FRONTEND_URL == "*":
    CORS_ALLOW_ALL_ORIGINS = True
else:
    CORS_ALLOWED_ORIGINS = [origin.strip() for origin in FRONTEND_URL.split(",")]
CORS_ALLOW_CREDENTIALS = True

# The address the servers and Git providers reach Orbit at (webhooks, the deploy hook in GitHub Actions).
PUBLIC_URL = env("PUBLIC_URL", default="http://localhost:8090").rstrip("/")

REST_FRAMEWORK = {
    # `Authorization: Session <opaque token>` (apps/accounts/authentication.py), forwarded by the Next BFF.
    "DEFAULT_AUTHENTICATION_CLASSES": ("apps.accounts.authentication.SessionTokenAuthentication",),
    # Private by default: a new view is closed unless it opts out.
    "DEFAULT_PERMISSION_CLASSES": ("apps.accounts.permissions.RolePermission",),
    "DEFAULT_PAGINATION_CLASS": None,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "config.exceptions.custom_exception_handler",
    "NUM_PROXIES": env.int("NUM_PROXIES", default=1),
    "DEFAULT_THROTTLE_CLASSES": ("rest_framework.throttling.AnonRateThrottle", "rest_framework.throttling.UserRateThrottle"),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/min",
        "user": "5000/hour",
        "login": "10/min",
        "hooks": "120/min",
    },
}

SPECTACULAR_SETTINGS = {"TITLE": "Orbit API", "VERSION": "1.0.0"}

# ---------------------------------------------------------------------------------------------------------------------
# Sessions of the control plane (apps/accounts). Opaque tokens, stored hashed, idle and absolute lifetimes.
# ---------------------------------------------------------------------------------------------------------------------
ORBIT_SESSION_IDLE = timedelta(hours=env.int("ORBIT_SESSION_IDLE_HOURS", default=12))
ORBIT_SESSION_ABSOLUTE = timedelta(days=env.int("ORBIT_SESSION_ABSOLUTE_DAYS", default=14))
ORBIT_INVITE_TTL = timedelta(hours=72)
ORBIT_SESSION_COOKIE = "orbit_session"

# Where every deployed environment lives on its server: <root>/<project>-<environment>.
ORBIT_SERVER_ROOT = env("ORBIT_SERVER_ROOT", default="/srv/orbit")
# SSH: connect timeout, and the longest a single remote command may run (a cold `docker compose build` can be long).
ORBIT_SSH_CONNECT_TIMEOUT = env.int("ORBIT_SSH_CONNECT_TIMEOUT", default=15)
ORBIT_COMMAND_TIMEOUT = env.int("ORBIT_COMMAND_TIMEOUT", default=3600)
# The demo provider simulates servers end to end (no cloud, no SSH, no money). Production may forbid it.
ORBIT_ALLOW_DEMO = env.bool("ORBIT_ALLOW_DEMO", default=True)
# Countries whose cloud regions Orbit offers (ISO codes, in display order). Empty: every region of every provider.
ORBIT_MARKETS = env.list("ORBIT_MARKETS", default=[])
# Seconds the demo executor waits between output lines, so a simulated deployment streams like a real one.
ORBIT_SIMULATION_DELAY = env.float("ORBIT_SIMULATION_DELAY", default=0.12)

# ---------------------------------------------------------------------------------------------------------------------
# Celery
# ---------------------------------------------------------------------------------------------------------------------
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/1")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_DEFAULT_QUEUE = "default"
# `deploys` carries the long SSH pipelines (deployments, backups, restores): a 20-minute build never delays a metric.
CELERY_TASK_ROUTES = {
    "apps.deployments.tasks.*": {"queue": "deploys"},
    "apps.backups.tasks.run_backup": {"queue": "deploys"},
    "apps.backups.tasks.run_restore": {"queue": "deploys"},
    "apps.refdata.tasks.run_sync": {"queue": "deploys"},
    "apps.servers.tasks.provision_server": {"queue": "deploys"},
    "apps.servers.tasks.bootstrap_server": {"queue": "deploys"},
    "apps.servers.tasks.finish_bootstrap": {"queue": "deploys"},
    "apps.servers.tasks.resize_server": {"queue": "deploys"},
    "apps.servers.tasks.delete_server": {"queue": "deploys"},
}
CELERY_BEAT_SCHEDULE = {
    "collect-metrics": {"task": "apps.servers.tasks.collect_all_metrics", "schedule": 60.0},
    "due-backups": {"task": "apps.backups.tasks.schedule_due_backups", "schedule": 60.0},
    "autoscale": {"task": "apps.scaling.tasks.evaluate_autoscaling", "schedule": 60.0},
    "prune-metrics": {"task": "apps.servers.tasks.prune_metrics", "schedule": 3600.0},
    "expire-sessions": {"task": "apps.accounts.tasks.purge_expired_sessions", "schedule": 3600.0},
}

LOG_LEVEL = env("LOG_LEVEL", default="INFO")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
    "loggers": {"paramiko": {"level": "WARNING"}, "botocore": {"level": "WARNING"}, "httpx": {"level": "WARNING"}},
}
