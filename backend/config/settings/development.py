"""Local machine profile, inside Docker (Postgres + Redis from compose)."""

from .base import *  # noqa: F401,F403

DEBUG = True
ALLOWED_HOSTS = ["*"]
EXPOSE_API_DOCS = True
