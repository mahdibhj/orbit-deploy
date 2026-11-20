"""What a demo server prints. Close to a real Docker Compose run of the django-next stack, so the demo teaches what a
real deployment looks like."""

import random


def clone(url, branch, sha):
    return [
        f"Cloning into '{url.rsplit('/', 1)[-1].removesuffix('.git') or 'app'}'...",
        "remote: Enumerating objects: 4182, done.",
        "remote: Counting objects: 100% (4182/4182), done.",
        "Receiving objects: 100% (4182/4182), 9.81 MiB | 24.10 MiB/s, done.",
        "Resolving deltas: 100% (2711/2711), done.",
        f"HEAD is now at {sha[:7]} on {branch}",
    ]


def build(services):
    lines = []
    built = [s["name"] for s in services if "built" in s.get("image", "") or s["name"] in ("backend", "frontend", "web", "app")]
    for name in built or ["app"]:
        lines += [
            f"#1 [{name} internal] load build definition from Dockerfile",
            f"#2 [{name} internal] load metadata for docker.io/library/{'node:22-alpine' if name in ('frontend', 'web') else 'python:3.12-slim'}",
            f"#3 [{name} 1/6] FROM docker.io/library/{'node:22-alpine' if name in ('frontend', 'web') else 'python:3.12-slim'}",
            f"#4 [{name} 2/6] WORKDIR /app  CACHED",
            f"#5 [{name} 3/6] COPY {'package.json package-lock.json' if name in ('frontend', 'web') else 'requirements.txt'} ./  CACHED",
            f"#6 [{name} 4/6] RUN {'npm ci' if name in ('frontend', 'web') else 'pip install --no-cache-dir -r requirements.txt'}  CACHED",
            f"#7 [{name} 5/6] COPY . .",
            f"#8 [{name} 6/6] RUN {'npm run build' if name in ('frontend', 'web') else 'python manage.py collectstatic --noinput'}",
        ]
        if name in ("frontend", "web"):
            lines += ["#8 4.1   ▲ Next.js 15.5.22", "#8 18.7  ✓ Compiled successfully", "#8 31.2  ✓ Generating static pages (24/24)"]
        else:
            lines += ["#8 2.3 164 static files copied to '/app/staticfiles'."]
        lines += [f"#9 exporting layers {round(random.uniform(1.2, 6.5), 1)}s done", f"#9 naming to docker.io/library/{name}:latest done", f" {name}  Built"]
    return lines


def tests():
    return [
        "Creating test database for alias 'default'...",
        "System check identified no issues (0 silenced).",
        "." * 64,
        "." * 48,
        "----------------------------------------------------------------------",
        f"Ran {random.randint(180, 420)} tests in {round(random.uniform(12, 40), 3)}s",
        "",
        "OK",
        "Destroying test database for alias 'default'...",
    ]


def release(services, project):
    lines = [f" Network {project}_default  Created"]
    for s in services:
        replicas = int(s.get("replicas", 1))
        for n in range(1, replicas + 1):
            suffix = f"-{n}" if replicas > 1 or not s.get("stateful") else ""
            lines.append(f" Container {project}-{s['name']}{suffix}  Recreated" if not s.get("stateful") else f" Container {project}-{s['name']}  Running")
    for s in services:
        if not s.get("stateful"):
            lines.append(f" Container {project}-{s['name']}  Started")
    return lines


def health(domain, path):
    target = f"https://{domain}{path}" if domain else f"http://127.0.0.1{path}"
    return [
        "All containers are running (healthy where a healthcheck is defined).",
        f"GET {target}",
        'HTTP/2 200  {"status":"ok","database":"ok"}',
    ]


def compose_ps(services, project):
    return [f"{project}-{s['name']}-1   {s.get('image', '')}   running   Up 3 minutes (healthy)" for s in services]


def service_logs(service, tail=50):
    samples = {
        "backend": [
            'INFO:     10.0.1.4:51234 - "GET /api/v1/health/ HTTP/1.1" 200 OK',
            'INFO:     10.0.1.4:51240 - "GET /api/v1/stories/ HTTP/1.1" 200 OK',
            "[INFO] Booting worker with pid: 9",
            'INFO:     10.0.1.4:51251 - "POST /api/v1/onboarding/sessions/ HTTP/1.1" 201 Created',
        ],
        "celery": [
            "[INFO/MainProcess] Task apps.stories.tasks.render_page[3f2a] received",
            "[INFO/ForkPoolWorker-2] Task apps.stories.tasks.render_page[3f2a] succeeded in 4.21s",
            "[INFO/MainProcess] celery@worker ready.",
        ],
        "frontend": ["▲ Next.js 15.5.22", "- Local: http://0.0.0.0:3000", "✓ Ready in 412ms"],
        "postgres": ["LOG:  checkpoint starting: time", "LOG:  checkpoint complete: wrote 42 buffers (0.3%)", "LOG:  database system is ready to accept connections"],
        "proxy": ['level=info msg="Configuration loaded from flags."', 'level=info msg="Starting provider *docker.Provider"'],
    }
    lines = samples.get(service, [f"{service} is running"])
    return [f"2026-11-15T{10 + i // 60:02d}:{i % 60:02d}:0{i % 10}Z {random.choice(lines)}" for i in range(min(tail, 40))]
