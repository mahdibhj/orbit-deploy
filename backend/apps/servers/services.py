import math
import random
import time

from django.conf import settings
from django.utils import timezone

from apps.audit.journal import record
from apps.providers.drivers import ProviderError, get_driver
from apps.realtime.broadcast import broadcast

from . import scripts
from .executor import CommandError, ConnectionFailed, connect
from .keys import installation_key
from .models import Server, ServerMetric

LOG_LIMIT = 200_000


def log(server: Server, line: str):
    stamp = timezone.now().strftime("%H:%M:%S")
    entry = f"[{stamp}] {line}"
    server.log = (server.log + entry + "\n")[-LOG_LIMIT:]
    Server.objects.filter(pk=server.pk).update(log=server.log)
    broadcast(f"server_{server.pk}", {"type": "log", "line": entry})


def set_status(server: Server, status: str, message: str = "", **fields):
    server.status = status
    server.status_message = message[:200]
    for key, value in fields.items():
        setattr(server, key, value)
    Server.objects.filter(pk=server.pk).update(status=status, status_message=server.status_message, **fields)
    broadcast(f"server_{server.pk}", {"type": "status", "status": status, "message": server.status_message})
    broadcast("activity", {"type": "server", "id": server.pk, "status": status})


def _driver(server):
    return get_driver(server.account.kind, server.account.credentials)


def _sim_sleep(seconds):
    delay = getattr(settings, "ORBIT_SIMULATION_DELAY", 0)
    if delay:
        time.sleep(seconds * delay / 0.12)


# --- Provisioning ------------------------------------------------------------------------------------------------------

def provision(server: Server):
    """Creates the machine at the provider, waits for an address, then for the bootstrap to finish."""
    key = installation_key()
    driver = _driver(server)
    try:
        log(server, f"Registering Orbit's SSH key with {server.get_provider_display()}")
        key_id = driver.ensure_ssh_key(f"orbit-{key.fingerprint[-12:].replace('/', '').replace('+', '')}", key.public_key, server.region)
        log(server, f"Creating {server.size} in {server.region} (Ubuntu 24.04)")
        state = driver.create_machine(
            name=server.name,
            region=server.region,
            size=server.size,
            ssh_key_id=key_id,
            user_data=scripts.bootstrap_script(key.public_key),
            public_key=key.public_key,
        )
        server.provider_id = state.id
        server.provider_meta = {**server.provider_meta, **state.meta}
        Server.objects.filter(pk=server.pk).update(provider_id=state.id, provider_meta=server.provider_meta)
        log(server, f"Machine {state.id} accepted, waiting for it to boot")

        deadline = time.monotonic() + 900
        while not (state.status == "running" and state.ipv4):
            if time.monotonic() > deadline:
                raise ProviderError("The machine did not start within 15 minutes.")
            time.sleep(0 if server.simulated else 5)
            state = driver.get_machine(server.provider_id, server.provider_meta)
            if state.meta:
                server.provider_meta = {**server.provider_meta, **state.meta}
        set_status(server, Server.Status.BOOTSTRAPPING, "Installing Docker and the firewall", ipv4=state.ipv4, ipv6=state.ipv6 or "", provider_meta=server.provider_meta)
        log(server, f"Machine is up at {state.ipv4}. Cloud-init is installing Docker (2–4 minutes)")
        wait_for_bootstrap(server)
    except (ProviderError, CommandError) as exc:
        fail(server, str(exc))
        return
    mark_ready(server)


def wait_for_bootstrap(server: Server, timeout=1200):
    if server.simulated:
        for line in [
            "==> Orbit bootstrap starting",
            "==> Adding a 2 GB swap file (small machine: a cold Next.js build needs it)",
            "==> Installing base packages",
            "==> Installing Docker Engine + Compose",
            "==> Firewall: SSH, HTTP and HTTPS only",
            "==> SSH: keys only",
            "==> Orbit bootstrap done: Docker version 27.3.1, build ce12230",
        ]:
            _sim_sleep(3)
            log(server, line)
        Server.objects.filter(pk=server.pk).update(os_name="Ubuntu 24.04.1 LTS (simulated)", docker_version="27.3.1")
        return
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        try:
            with connect(server) as ssh:
                facts = ssh.run(scripts.FACTS, check=False).output
                if "READY" in facts.split():
                    record_facts(server, facts)
                    return
                last_error = "bootstrap still running"
        except ConnectionFailed as exc:
            last_error = str(exc)
            if "host key changed" in last_error:
                raise
        time.sleep(10)
    raise CommandError(f"The server did not finish its setup in time ({last_error}).")


def record_facts(server, facts: str):
    os_name = docker = ""
    for line in facts.splitlines():
        if line.startswith("OS "):
            os_name = line[3:].strip()
        elif line.startswith("DOCKER "):
            docker = line[7:].strip()
    server.os_name, server.docker_version = os_name, docker
    Server.objects.filter(pk=server.pk).update(os_name=os_name, docker_version=docker)


def bootstrap_custom(server: Server):
    """A server you brought: Orbit connects with its key (which you added to authorized_keys) and runs the bootstrap."""
    try:
        log(server, f"Connecting to {server.ssh_user}@{server.ipv4}:{server.ssh_port}")
        with connect(server) as ssh:
            log(server, "Connected. Running the bootstrap (Docker, firewall, fail2ban, unattended upgrades)")
            ssh.run(scripts.bootstrap_script(), on_line=lambda line: log(server, line))
            record_facts(server, ssh.run(scripts.FACTS, check=False).output)
    except CommandError as exc:
        fail(server, str(exc))
        return
    mark_ready(server)


def fail(server, message):
    log(server, f"ERROR: {message}")
    set_status(server, Server.Status.ERROR, message[:200], error=message)
    record("server.error", f"Server {server.name}: {message[:200]}", target=server, level="error", link=f"/servers/{server.pk}")


def mark_ready(server):
    set_status(server, Server.Status.READY, "", ready_at=timezone.now(), last_seen_at=timezone.now(), error="", failed_checks=0)
    log(server, "Server is ready.")
    record("server.ready", f"Server {server.name} is ready", target=server, level="success", link=f"/servers/{server.pk}")
    from apps.deployments.services import release_waiting

    release_waiting(server)


# --- Day-2 operations --------------------------------------------------------------------------------------------------

def resize(server: Server, size: str, specs: dict):
    previous = server.status
    set_status(server, Server.Status.RESIZING, f"Resizing to {size}")
    log(server, f"Resizing {server.size} → {size}. The server is offline for a few minutes.")
    try:
        _driver(server).resize_machine(server.provider_id, size, server.provider_meta, on_step=lambda m: log(server, m))
    except ProviderError as exc:
        fail(server, str(exc))
        return
    fields = {"size": size, **specs}
    Server.objects.filter(pk=server.pk).update(**fields)
    for key, value in fields.items():
        setattr(server, key, value)
    set_status(server, Server.Status.READY if previous != Server.Status.ERROR else previous, "")
    log(server, f"Resized to {size}. Containers restart on their own (restart: unless-stopped).")
    record("scaling.changed", f"Server {server.name} resized to {size}", target=server, level="success", link=f"/servers/{server.pk}")


def reboot(server: Server):
    set_status(server, Server.Status.REBOOTING, "Rebooting")
    try:
        if server.managed:
            _driver(server).reboot_machine(server.provider_id, server.provider_meta)
        else:
            with connect(server) as ssh:
                ssh.run("(sleep 1; reboot) >/dev/null 2>&1 &", check=False)
        time.sleep(0 if server.simulated else 30)
    except (ProviderError, CommandError) as exc:
        fail(server, str(exc))
        return
    set_status(server, Server.Status.READY, "")
    log(server, "Reboot requested; the server comes back in about a minute.")


def destroy(server: Server):
    set_status(server, Server.Status.DELETING, "Deleting the machine")
    try:
        if server.managed and server.provider_id:
            _driver(server).delete_machine(server.provider_id, server.provider_meta)
    except ProviderError as exc:
        fail(server, str(exc))
        return
    set_status(server, Server.Status.DELETED, "")
    record("server.deleted", f"Server {server.name} was deleted", target=server, level="warning")


def apply_firewall(server: Server):
    log(server, "Applying firewall rules")
    with connect(server) as ssh:
        ssh.run(
            scripts.firewall_script(server.firewall),
            on_line=lambda line: log(server, line),
            sim=[f"[ {i + 1}] {r['port']}/{r.get('protocol', 'tcp')}  ALLOW IN  {r.get('source', 'any')}" for i, r in enumerate(server.firewall)],
        )
    record("server.firewall", f"Firewall of {server.name} updated ({len(server.firewall)} rules)", target=server)


# --- Metrics -----------------------------------------------------------------------------------------------------------

def collect(server: Server):
    try:
        if server.simulated:
            data = simulated_metrics(server)
        else:
            with connect(server) as ssh:
                data = scripts.parse_metrics(ssh.run(scripts.METRICS, timeout=60).output)
    except CommandError:
        failed = server.failed_checks + 1
        Server.objects.filter(pk=server.pk).update(failed_checks=failed)
        if failed == 3 and server.status == Server.Status.READY:
            set_status(server, Server.Status.UNREACHABLE, "Not answering over SSH")
            record("server.unreachable", f"Server {server.name} stopped answering", target=server, level="error", link=f"/servers/{server.pk}")
        return None
    metric = ServerMetric.objects.create(server=server, **data)
    updates = {"last_seen_at": timezone.now(), "failed_checks": 0}
    Server.objects.filter(pk=server.pk).update(**updates)
    if server.status == Server.Status.UNREACHABLE:
        set_status(server, Server.Status.READY, "")
        record("server.ready", f"Server {server.name} is answering again", target=server, level="success")
    broadcast(f"server_{server.pk}", {"type": "metric", "metric": metric_dict(metric)})
    return metric


def metric_dict(m: ServerMetric):
    return {
        "t": m.created_at.isoformat(),
        "cpu": m.cpu_percent,
        "memory": m.memory_percent,
        "disk": m.disk_percent,
        "load": m.load1,
        "memory_used": m.memory_used,
        "memory_total": m.memory_total,
        "disk_used": m.disk_used,
        "disk_total": m.disk_total,
    }


def simulated_metrics(server: Server) -> dict:
    """Smooth, plausible numbers: a daily wave plus noise, heavier when more replicas run."""
    from apps.projects.models import Environment

    now = time.time()
    containers = []
    weight = 0
    for env in Environment.objects.filter(server=server).exclude(services=[]):
        for service in env.services:
            for n in range(1, int(service.get("replicas", 1)) + 1):
                weight += 1
                cpu = max(0.1, random.gauss(4 if service.get("stateful") else 9, 3))
                containers.append(
                    {
                        "name": f"{env.compose_project_name or env.slug}-{service['name']}-{n}",
                        "project": env.compose_project_name or env.slug,
                        "service": service["name"],
                        "state": "running",
                        "status": "Up (healthy)",
                        "image": service.get("image", ""),
                        "cpu": round(cpu, 1),
                        "mem": round(max(0.5, random.gauss(6, 2)), 1),
                        "mem_usage": "",
                    }
                )
    wave = (math.sin(now / 900 + server.pk) + 1) / 2
    cpu = min(97.0, max(1.0, 8 + weight * 2.5 + wave * 35 + random.gauss(0, 4)))
    total_mem = int((server.memory_gb or 2) * 1024**3)
    mem_pct = min(95.0, max(10.0, 25 + weight * 3 + wave * 15 + random.gauss(0, 2)))
    total_disk = int((server.disk_gb or 40) * 1024**3)
    disk_pct = min(90.0, 18 + weight * 1.2)
    return {
        "cpu_percent": round(cpu, 1),
        "memory_percent": round(mem_pct, 1),
        "memory_total": total_mem,
        "memory_used": int(total_mem * mem_pct / 100),
        "disk_percent": round(disk_pct, 1),
        "disk_total": total_disk,
        "disk_used": int(total_disk * disk_pct / 100),
        "load1": round(cpu / 100 * max(server.vcpus, 1), 2),
        "containers": containers,
    }
