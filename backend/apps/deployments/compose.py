"""Orbit's own Compose overlay, and reading what a project's compose files define.

The overlay (`.orbit/docker-compose.orbit.yml`, added after the project's own files) is how Orbit scales a service
without touching the repository: `deploy.replicas`, and `container_name: !reset null` because a fixed container name
(many compose files set one per service) can only exist once."""

import json

from apps.projects.templates import classify

HEADER = "# Managed by Orbit (Scaling tab). Do not edit on the server: it is rewritten at each deployment.\n"


def overlay(services: list[dict]) -> str:
    scaled = [s for s in services if s.get("scalable") and int(s.get("replicas", 1)) > 1]
    if not scaled:
        return HEADER + "services: {}\n"
    lines = [HEADER.rstrip("\n"), "services:"]
    for s in scaled:
        lines += [f"  {s['name']}:", "    container_name: !reset null", "    deploy:", f"      replicas: {int(s['replicas'])}"]
    return "\n".join(lines) + "\n"


def parse_config(output: str, previous: list[dict]) -> tuple[str, list[dict]]:
    """From `docker compose config --format json`: the project name and the services, keeping the replica counts
    already chosen in Orbit."""
    start = output.find("{")
    data = json.loads(output[start:]) if start >= 0 else {}
    replicas = {s["name"]: int(s.get("replicas", 1)) for s in previous}
    services = []
    for name, spec in (data.get("services") or {}).items():
        image = spec.get("image") or f"{name} (built)"
        publishes = any(p.get("published") for p in spec.get("ports") or [] if isinstance(p, dict))
        info = classify(name, image, publishes)
        count = replicas.get(name, int((spec.get("deploy") or {}).get("replicas") or 1))
        services.append(
            {"name": name, "image": image, "replicas": count if info["scalable"] else 1, "built": bool(spec.get("build")), **info}
        )
    return data.get("name", ""), services
