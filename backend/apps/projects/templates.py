"""Stacks Orbit knows how to run well. A template only pre-fills choices (compose files, health check, tests, backup
targets, the preparation a first start needs); every value stays editable, and any Compose project works with
`compose`. `django-next` is a common production shape: Traefik in front, a Next.js BFF, a Django ASGI backend, Celery
workers and beat, Postgres 16 and Redis, with production overlays named explicitly."""

STATEFUL_IMAGES = ("postgres", "mysql", "mariadb", "redis", "valkey", "mongo", "rabbitmq", "elasticsearch", "minio", "clickhouse")
EDGE_IMAGES = ("traefik", "nginx", "caddy", "haproxy", "docker-socket-proxy")
SINGLETON_NAMES = ("beat", "scheduler", "cron", "dockersocket", "migrate")

TEMPLATES = {
    "django-next": {
        "label": "Django + Next.js",
        "description": "Django REST + Celery + Channels, a Next.js frontend, Postgres, Redis and Traefik.",
        "compose_files": ["docker-compose.yml", "docker-compose.prod.yml"],
        "health_path": "/api/v1/health/",
        "env_example": ".env.production.example",
        "test_command": (
            "docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm --no-deps "
            "-e DJANGO_SETTINGS_MODULE=config.settings.test backend python manage.py test"
        ),
        "backup": {
            "db_service": "postgres",
            "db_user_var": "POSTGRES_USER",
            "db_name_var": "POSTGRES_DB",
            "volume_paths": ["volumes/media", "volumes/private"],
        },
        # What deploy/deploy.sh does before the first `up`: bind-mounted folders owned by the image's uid, ACME storage.
        "prepare": [
            "mkdir -p volumes/media volumes/private volumes/postgres_data volumes/redis volumes/letsencrypt",
            "chown -R 10001:10001 volumes/media volumes/private 2>/dev/null || true",
            "touch volumes/letsencrypt/acme.json && chmod 600 volumes/letsencrypt/acme.json",
        ],
        "preflight": "django-next",
        # Reference data (Project > Reference data): authored on one machine, carried to every environment by Orbit.
        # The application decides what travels and imports it with this command (see tools/push_reference.py).
        "reference_data": {"service": "backend", "command": "python manage.py import_reference_data /reference"},
        # The variables this stack cannot start without: the database, the Django host list and Traefik's ACME e-mail.
        "required_vars": ["ACME_EMAIL", "POSTGRES_PASSWORD", "ALLOWED_HOSTS"],
        "services": [
            {"name": "postgres", "image": "postgres:16-alpine"},
            {"name": "redis", "image": "redis:7-alpine"},
            {"name": "backend", "image": "backend (built)"},
            {"name": "celery", "image": "backend (built)"},
            {"name": "celery-beat", "image": "backend (built)"},
            {"name": "frontend", "image": "frontend (built)"},
            {"name": "dockersocket", "image": "tecnativa/docker-socket-proxy:0.2.0"},
            {"name": "proxy", "image": "traefik:v3.1"},
        ],
        "ci": "django-next",
        "icon": "layers",
    },
    "nextjs": {
        "label": "Next.js",
        "description": "A Next.js app (standalone output) with its own Dockerfile and compose file.",
        "compose_files": ["docker-compose.yml"],
        "health_path": "/",
        "env_example": ".env.example",
        "test_command": "",
        "backup": {"db_service": "", "db_user_var": "", "db_name_var": "", "volume_paths": []},
        "prepare": [],
        "preflight": "generic",
        "services": [{"name": "web", "image": "web (built)"}],
        "ci": "node",
        "icon": "globe",
    },
    "django": {
        "label": "Django API",
        "description": "Django + Postgres (+ Redis/Celery if your compose file has them).",
        "compose_files": ["docker-compose.yml", "docker-compose.prod.yml"],
        "health_path": "/api/v1/health/",
        "env_example": ".env.example",
        "test_command": "",
        "backup": {"db_service": "postgres", "db_user_var": "POSTGRES_USER", "db_name_var": "POSTGRES_DB", "volume_paths": []},
        "prepare": [],
        "preflight": "generic",
        "services": [{"name": "postgres", "image": "postgres:16-alpine"}, {"name": "web", "image": "web (built)"}],
        "ci": "python",
        "icon": "server",
    },
    "compose": {
        "label": "Any Docker Compose app",
        "description": "Bring any compose.yml. Orbit builds and runs it as is.",
        "compose_files": ["docker-compose.yml"],
        "health_path": "/",
        "env_example": ".env.example",
        "test_command": "",
        "backup": {"db_service": "", "db_user_var": "", "db_name_var": "", "volume_paths": []},
        "prepare": [],
        "preflight": "generic",
        "services": [{"name": "app", "image": "app"}],
        "ci": "none",
        "icon": "box",
    },
}


def get(template: str) -> dict:
    return TEMPLATES.get(template, TEMPLATES["compose"])


def classify(name: str, image: str = "", publishes_ports: bool = False) -> dict:
    """Whether a service may run several copies. Databases and caches hold state; the proxy owns ports 80/443; a
    scheduler run twice runs every job twice; a service publishing a host port cannot bind it twice."""
    lowered_image = (image or "").lower()
    lowered = name.lower()
    if any(s in lowered_image for s in STATEFUL_IMAGES) or lowered in ("db", "database", "postgres", "redis", "cache"):
        return {"scalable": False, "stateful": True, "reason": "Holds data: one copy only (scale its server instead)."}
    if any(s in lowered_image for s in EDGE_IMAGES) or lowered in ("proxy", "traefik", "nginx", "caddy"):
        return {"scalable": False, "stateful": False, "reason": "The entry point owns ports 80/443: one copy."}
    if any(s in lowered for s in SINGLETON_NAMES):
        return {"scalable": False, "stateful": False, "reason": "A scheduler: two copies would run every job twice."}
    if publishes_ports:
        return {"scalable": False, "stateful": False, "reason": "Publishes a host port, which only one copy can bind."}
    return {"scalable": True, "stateful": False, "reason": ""}


def default_services(template: str) -> list[dict]:
    return [{**s, "replicas": 1, **classify(s["name"], s["image"])} for s in get(template)["services"]]
