"""Checks run before every deployment, and shown on the environment page so nothing is a surprise.

The `django-next` rules: no development settings, no placeholder left, no local address, no test key (Stripe,
Clerk, when the project uses them) on a public deployment. An `error` blocks the deployment; a `warning` is shown and lets it through."""

import socket

from .envfill import PLACEHOLDER
from .templates import get as get_template


def _check(ok, level, title, detail=""):
    return {"ok": bool(ok), "level": "ok" if ok else level, "title": title, "detail": detail}


def preflight(environment) -> list[dict]:
    variables = {v.key: v.value or "" for v in environment.variables.all()}
    template = get_template(environment.project.template)
    checks = []

    server = environment.server
    checks.append(_check(server is not None, "error", "A server is assigned", "Pick the server this environment runs on."))
    if server is not None:
        checks.append(
            _check(server.status == "ready", "warning" if server.status in ("provisioning", "bootstrapping") else "error",
                   f"Server {server.name} is ready", f"It is {server.get_status_display().lower()}.")
        )
    checks.append(_check(bool(environment.project.repo_url) or (server and server.simulated), "error", "A Git repository is set"))

    placeholders = sorted(k for k, v in variables.items() if PLACEHOLDER.search(v))
    checks.append(
        _check(not placeholders, "error", "No placeholder left in the variables",
               ("Still to fill: " + ", ".join(placeholders[:8]) + ("…" if len(placeholders) > 8 else "")) if placeholders else "")
    )

    if template.get("preflight") == "django-next" and environment.kind in ("production", "staging"):
        # A server reachable from the internet, test or not: the development file and local addresses never belong there.
        local = [k for k in ("ALLOWED_HOSTS", "FRONTEND_URL", "PUBLIC_BASE_URL", "PUBLIC_SITE_URL")
                 if any(x in variables.get(k, "") for x in ("ngrok", "trycloudflare", "localhost:", "127.0.0.1:"))]
        checks.append(
            _check(not local, "error", "No local or tunnel address in the variables",
                   f"{', '.join(local)} point to your computer (ngrok, localhost…). Use this environment's domain.")
        )
        dev_signs = [
            k for k, bad in (("DJANGO_SETTINGS_MODULE", "development"), ("ENVIRONMENT", "development"), ("PUBLIC_SITE_URL", "localhost"), ("FRONTEND_URL", "*"))
            if bad in variables.get(k, "")
        ]
        checks.append(
            _check(not dev_signs, "error", "The variables are the production ones",
                   f"{', '.join(dev_signs)} come from the development file (.env.example). Variables → Import → paste "
                   f"{template.get('env_example', '.env.production.example')} with “Replace current values” on.")
        )
        missing = [k for k in template.get("required_vars", []) if not variables.get(k, "").strip()]
        checks.append(
            _check(not missing, "error", "Every required variable is set",
                   ("Missing or empty: " + ", ".join(missing)) if missing else "")
        )

    if template.get("preflight") == "django-next" and environment.kind == "production":
        settings_module = variables.get("DJANGO_SETTINGS_MODULE", "")
        if settings_module:
            dev_module = settings_module.rsplit(".", 1)[-1] in ("development", "dev", "local", "test", "testing")
            checks.append(
                _check(not dev_module, "error", "Django runs its production settings",
                       f"DJANGO_SETTINGS_MODULE is {settings_module}: point it to your production settings module.")
            )
        if "DEBUG" in variables:
            checks.append(
                _check(variables["DEBUG"].strip().lower() not in ("1", "true", "yes", "on"), "error", "DEBUG is off",
                       "Set DEBUG=False: debug pages leak settings and source code.")
            )
        for key in ("CLERK_SECRET_KEY", "STRIPE_SECRET_KEY"):
            if key in variables:
                checks.append(
                    _check("_test_" not in variables[key], "error", f"{key} is a live key",
                           "A test key on a public deployment: use the live key (…_live_…).")
                )
        if "CLERK_PUBLISHABLE_KEY" in variables:
            checks.append(
                _check(variables["CLERK_PUBLISHABLE_KEY"].startswith("pk_live_"), "error", "CLERK_PUBLISHABLE_KEY is a live key",
                       "It should start with pk_live_.")
            )
        if "FERNET_KEY" in variables:
            checks.append(
                _check(True, "warning", "FERNET_KEY is kept by Orbit",
                       "Also keep a copy offline (password manager): the private media is unreadable without it, and backups do not contain it.")
            )

    checks.append(
        _check(bool(environment.domain), "warning", "A domain is set",
               "Without a domain there is no HTTPS certificate and the health check uses the server's IP.")
    )
    if environment.domain and server is not None and not server.simulated:
        ok, detail = dns_points_to(environment.domain, server)
        checks.append(_check(ok, "warning", f"{environment.domain} points to the server", detail))

    if environment.ci_mode != "manual" and not environment.project.repo_url.startswith(("https://github.com", "git@github.com", "https://gitlab", "git@gitlab")):
        checks.append(_check(False, "warning", "Push-to-deploy needs a GitHub or GitLab repository", "Other hosts: call the deploy hook from your CI."))
    return checks


def blocking(checks) -> list[dict]:
    return [c for c in checks if not c["ok"] and c["level"] == "error"]


def dns_points_to(domain: str, server) -> tuple[bool, str]:
    try:
        infos = socket.getaddrinfo(domain, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return False, f"{domain} does not resolve yet. Create an A record pointing to {server.ipv4}."
    addresses = sorted({info[4][0] for info in infos})
    expected = {a for a in (server.ipv4, server.ipv6) if a}
    if expected & set(addresses):
        return True, f"Resolves to {', '.join(addresses)}."
    return False, (
        f"Resolves to {', '.join(addresses)}, not to the server ({server.ipv4}). Update the A record. "
        "Behind Cloudflare's proxy this is expected; then disable the check."
    )
