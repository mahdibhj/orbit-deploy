FROM python:3.12-slim

WORKDIR /app

# gcc/libpq-dev build the psycopg2 wheel; git + openssh-client let Orbit check a repository (`git ls-remote`) with a
# project's deploy key before anything is deployed. Everything else Orbit does on a server goes over paramiko.
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    libffi-dev \
    git \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# The Django admin's CSS/JS, collected at build time with throwaway values (nothing here survives into the container).
RUN API_SECRET_KEY=build-time-only-never-used-at-runtime-0123456789 \
    FERNET_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')" \
    DATABASE_URL=sqlite:///build.sqlite3 DJANGO_SETTINGS_MODULE=config.settings.local \
    python manage.py collectstatic --noinput && rm -f build.sqlite3

# Not root: Orbit reads its code and talks to the network; it writes nothing on its own disk.
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home-dir /app app
USER app

EXPOSE 8000

# ASGI: one entrypoint for HTTP and the WebSocket that streams deployment logs. Celery overrides this command.
CMD ["gunicorn", "config.asgi:application", "-k", "uvicorn.workers.UvicornWorker", "--workers", "2", "--bind", "0.0.0.0:8000", "--timeout", "120", "--graceful-timeout", "120"]
