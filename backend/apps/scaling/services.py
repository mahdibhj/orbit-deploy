import shlex
from datetime import timedelta

from django.utils import timezone

from apps.audit.journal import record
from apps.deployments.compose import overlay
from apps.projects.models import Environment
from apps.servers.executor import CommandError, connect
from apps.servers.models import ServerMetric
from config.exceptions import OrbitError

from .models import AutoscaleRule, ScalingEvent

MAX_REPLICAS = 20
SERVER_SATURATED = 85


def validate(env: Environment, service: str, replicas: int) -> dict:
    spec = next((s for s in env.services if s["name"] == service), None)
    if spec is None:
        raise OrbitError(f"No service named {service} in this environment.", code="invalid")
    if not spec.get("scalable"):
        raise OrbitError(spec.get("reason") or "This service runs as a single copy.", code="not_scalable")
    if not 1 <= replicas <= MAX_REPLICAS:
        raise OrbitError(f"Between 1 and {MAX_REPLICAS} copies.", code="invalid")
    if env.current_deployment_id is None:
        raise OrbitError("Deploy the environment once before scaling it.", code="not_deployed")
    return spec


def apply(event: ScalingEvent):
    """Writes the new overlay and asks Compose for the new count of that one service; nothing else restarts."""
    env = Environment.objects.select_related("server", "project").get(pk=event.environment_id)
    services = [dict(s) for s in env.services]
    for s in services:
        if s["name"] == event.service:
            s["replicas"] = event.to_replicas
    try:
        with connect(env.server) as ssh:
            ssh.write_file(f"{env.path}/.orbit/docker-compose.orbit.yml", overlay(services), mode=0o644)
            ssh.run(
                f"cd {shlex.quote(env.path)} && {env.compose_command()} up -d --no-deps --scale {shlex.quote(event.service)}={event.to_replicas} {shlex.quote(event.service)}",
                timeout=900,
                sim=[f" Container {env.compose_project_name}-{event.service}-{n}  Started" for n in range(1, event.to_replicas + 1)],
            )
    except CommandError as exc:
        ScalingEvent.objects.filter(pk=event.pk).update(status="failed", error=str(exc)[:2000])
        record("scaling.failed", f"Scaling {event.service} of {env} failed: {str(exc)[:150]}", target=env, project_id=env.project_id, level="error")
        return
    Environment.objects.filter(pk=env.pk).update(services=services)
    ScalingEvent.objects.filter(pk=event.pk).update(status="done")
    how = "Autoscaling" if event.automatic else (event.actor.display_name if event.actor_id else "Orbit")
    record(
        "scaling.changed", f"{how} scaled {event.service} of {env}: {event.from_replicas} → {event.to_replicas} ({event.reason})",
        actor=event.actor, target=env, project_id=env.project_id, level="success", link=f"/projects/{env.project_id}?env={env.id}&tab=scaling",
    )


def request_scale(env, service, replicas, *, actor=None, reason="", automatic=False):
    spec = validate(env, service, replicas)
    current = int(spec.get("replicas", 1))
    if current == replicas:
        return None
    event = ScalingEvent.objects.create(
        environment=env, service=service, from_replicas=current, to_replicas=replicas, reason=reason[:300] or "set by hand",
        automatic=automatic, actor=actor if getattr(actor, "is_authenticated", False) else None, status="pending",
    )
    from .tasks import apply_scaling

    apply_scaling.delay(event.pk)
    return event


def service_load(env, service, metric, minutes):
    """Average load of one copy of `service`, and of the whole machine, over the last `minutes`."""
    since = timezone.now() - timedelta(minutes=minutes)
    rows = list(ServerMetric.objects.filter(server=env.server, created_at__gte=since).only("cpu_percent", "memory_percent", "containers"))
    if len(rows) < max(2, minutes // 2):
        return None, None
    per_copy = []
    for row in rows:
        values = [c.get("cpu" if metric == "cpu" else "mem", 0) for c in row.containers if c.get("service") == service and (not env.compose_project_name or c.get("project") in ("", env.compose_project_name))]
        if values:
            per_copy.append(sum(values) / len(values))
    machine = sum(r.cpu_percent if metric == "cpu" else r.memory_percent for r in rows) / len(rows)
    return (sum(per_copy) / len(per_copy) if per_copy else None), machine


def evaluate(rule: AutoscaleRule):
    env = rule.environment
    if env.server is None or env.current_deployment_id is None or env.status == Environment.Status.DEPLOYING:
        return
    now = timezone.now()
    if rule.last_action_at and now - rule.last_action_at < timedelta(minutes=rule.cooldown_minutes):
        return
    spec = next((s for s in env.services if s["name"] == rule.service), None)
    if spec is None or not spec.get("scalable"):
        return
    current = int(spec.get("replicas", 1))
    per_copy, machine = service_load(env, rule.service, rule.metric, rule.sustained_minutes)
    if per_copy is None:
        return
    target = current
    reason = ""
    if per_copy > rule.scale_up_above and current < rule.max_replicas:
        if machine >= SERVER_SATURATED:
            ScalingEvent.objects.create(
                environment=env, kind=ScalingEvent.Kind.RECOMMENDATION, service=rule.service, from_replicas=current, to_replicas=current,
                reason=f"{rule.service} is busy ({per_copy:.0f}% per copy) but {env.server.name} itself is at {machine:.0f}%: another copy would not help. Resize the server.",
                automatic=True,
            )
            record("scaling.recommendation", f"{env.server.name} is saturated ({machine:.0f}% {rule.metric}): resize it to give {rule.service} more room", target=env, project_id=env.project_id, level="warning", link=f"/servers/{env.server_id}")
            AutoscaleRule.objects.filter(pk=rule.pk).update(last_action_at=now)
            return
        target, reason = current + 1, f"{rule.metric} {per_copy:.0f}% per copy > {rule.scale_up_above}% for {rule.sustained_minutes} min"
    elif per_copy < rule.scale_down_below and current > max(rule.min_replicas, 1):
        target, reason = current - 1, f"{rule.metric} {per_copy:.0f}% per copy < {rule.scale_down_below}% for {rule.sustained_minutes} min"
    elif current < rule.min_replicas:
        target, reason = rule.min_replicas, "below the rule's minimum"
    if target != current:
        AutoscaleRule.objects.filter(pk=rule.pk).update(last_action_at=now)
        request_scale(env, rule.service, target, reason=reason, automatic=True)
