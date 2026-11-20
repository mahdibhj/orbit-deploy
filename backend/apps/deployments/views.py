import shlex

from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.accounts.permissions import require_role
from apps.audit.journal import record
from apps.projects.models import Environment
from apps.servers.executor import CommandError, connect
from config.exceptions import OrbitError

from . import simulation
from .models import Deployment, LogLine
from .serializers import DeploymentListSerializer, DeploymentSerializer
from .services import create_deployment


class DeploymentViewSet(viewsets.ReadOnlyModelViewSet):
    def get_queryset(self):
        qs = Deployment.objects.select_related("environment__project", "environment__server", "created_by")
        params = self.request.query_params
        if env := params.get("environment"):
            qs = qs.filter(environment_id=env)
        if project := params.get("project"):
            qs = qs.filter(environment__project_id=project)
        if state := params.get("status"):
            qs = qs.filter(status=state)
        return qs

    def get_serializer_class(self):
        return DeploymentSerializer if self.action == "retrieve" else DeploymentListSerializer

    def list(self, request, *args, **kwargs):
        limit = min(int(request.query_params.get("limit", 50)), 200)
        return Response(DeploymentListSerializer(self.get_queryset()[:limit], many=True).data)

    @action(detail=True, methods=["get"])
    def logs(self, request, pk=None):
        deployment = self.get_object()
        after = int(request.query_params.get("after", 0))
        lines = LogLine.objects.filter(deployment=deployment, seq__gt=after).values("seq", "step", "text", "level")[:5000]
        return Response({"lines": list(lines), "status": deployment.status})

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        deployment = self.get_object()
        if deployment.status in (Deployment.Status.QUEUED, Deployment.Status.WAITING):
            Deployment.objects.filter(pk=deployment.pk).update(status=Deployment.Status.CANCELLED, error="Cancelled before it started.")
        elif deployment.status == Deployment.Status.RUNNING:
            Deployment.objects.filter(pk=deployment.pk).update(cancel_requested=True)
        else:
            raise OrbitError("This deployment has already finished.", code="finished", status_code=409)
        record("deployment.cancel", f"{request.user.display_name} cancelled {deployment.environment} #{deployment.number}", actor=request.user, target=deployment, project_id=deployment.environment.project_id)
        return Response(status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["post"])
    def redeploy(self, request, pk=None):
        source = self.get_object()
        new = create_deployment(
            source.environment, trigger=Deployment.Trigger.REDEPLOY, actor=request.user, sha=source.commit_sha,
            message=source.commit_message, author=source.commit_author, branch=source.branch,
        )
        return Response(DeploymentSerializer(new).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def rollback(self, request, pk=None):
        """Puts this (older, successful) version live again, through a normal deployment of its commit."""
        target = self.get_object()
        if target.status != Deployment.Status.SUCCEEDED or not target.commit_sha:
            raise OrbitError("Only a deployment that went live can be rolled back to.", code="invalid")
        new = create_deployment(
            target.environment, trigger=Deployment.Trigger.ROLLBACK, actor=request.user, sha=target.commit_sha,
            message=f"Rollback to #{target.number}: {target.commit_message}"[:300], author=target.commit_author,
            branch=target.branch, rollback_of=target,
        )
        return Response(DeploymentSerializer(new).data, status=status.HTTP_201_CREATED)


@api_view(["POST"])
def deploy_environment(request, pk):
    env = Environment.objects.select_related("server", "project").filter(pk=pk).first()
    if env is None:
        raise OrbitError("No such environment.", code="not_found", status_code=404)
    from apps.projects.checks import blocking, preflight

    if not request.data.get("force"):
        problems = blocking(preflight(env))
        if problems:
            lines = [f"• {p['title']}" + (f": {p['detail']}" if p["detail"] else "") for p in problems]
            raise OrbitError(f"Fix {'this' if len(problems) == 1 else f'these {len(problems)} things'} first:\n" + "\n".join(lines), code="preflight_failed")
    deployment = create_deployment(
        env, trigger=Deployment.Trigger.MANUAL, actor=request.user, sha=(request.data.get("sha") or "").strip(),
        message=request.data.get("message", ""), branch=request.data.get("branch") or None,
    )
    return Response(DeploymentSerializer(deployment).data, status=status.HTTP_201_CREATED)


def _env_ssh(pk):
    env = Environment.objects.select_related("server", "project").filter(pk=pk).first()
    if env is None or env.server is None:
        raise OrbitError("This environment has no server.", code="no_server", status_code=404)
    try:
        return env, connect(env.server)
    except CommandError as exc:
        raise OrbitError(str(exc), code="unreachable", status_code=502) from exc


def _service_name(env, service):
    if service and service not in {s["name"] for s in env.services}:
        raise OrbitError("Unknown service.", code="invalid")
    return service


@api_view(["GET"])
def service_logs(request, pk):
    """The last lines a service printed: the first place to look when something misbehaves."""
    env, ssh = _env_ssh(pk)
    service = _service_name(env, request.query_params.get("service", ""))
    tail = min(int(request.query_params.get("tail", 200)), 2000)
    with ssh:
        try:
            out = ssh.run(
                f"cd {shlex.quote(env.path)} && {env.compose_command()} logs --no-color --timestamps --tail {tail} {shlex.quote(service) if service else ''}",
                timeout=30, check=False, sim=simulation.service_logs(service or "backend", tail),
            ).output
        except CommandError as exc:
            raise OrbitError(str(exc), code="command_failed", status_code=502) from exc
    return Response({"service": service, "lines": out.splitlines()[-tail:]})


@api_view(["GET"])
def service_status(request, pk):
    env, ssh = _env_ssh(pk)
    with ssh:
        out = ssh.run(
            f"cd {shlex.quote(env.path)} && {env.compose_command()} ps -a --format '{{{{.Service}}}}\t{{{{.Name}}}}\t{{{{.State}}}}\t{{{{.Status}}}}'",
            timeout=30, check=False,
            sim=[f"{s['name']}\t{env.compose_project_name or env.project.slug}-{s['name']}-{n}\trunning\tUp 2 hours (healthy)" for s in env.services for n in range(1, int(s.get('replicas', 1)) + 1)],
        ).output
    containers = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 4:
            containers.append({"service": parts[0], "name": parts[1], "state": parts[2], "status": parts[3]})
    return Response(containers)


@api_view(["POST"])
@permission_classes([require_role(Role.DEVELOPER)])
def restart_service(request, pk):
    env, ssh = _env_ssh(pk)
    service = _service_name(env, request.data.get("service", ""))
    with ssh:
        try:
            ssh.run(f"cd {shlex.quote(env.path)} && {env.compose_command()} restart {shlex.quote(service) if service else ''}", timeout=300, sim=[])
        except CommandError as exc:
            raise OrbitError(str(exc), code="command_failed", status_code=502) from exc
    record("environment.restarted", f"{request.user.display_name} restarted {service or 'every service'} of {env}", actor=request.user, target=env, project_id=env.project_id)
    return Response({"ok": True})


@api_view(["POST"])
@permission_classes([require_role(Role.ADMIN)])
def stop_environment(request, pk):
    env, ssh = _env_ssh(pk)
    if request.data.get("confirm") != env.slug:
        raise OrbitError("Type the environment's slug to confirm.", code="confirm_required")
    with ssh:
        try:
            # `down` without -v: the volumes (the database!) stay. Deploy again to start it.
            ssh.run(f"cd {shlex.quote(env.path)} && {env.compose_command()} down", timeout=300, sim=[])
        except CommandError as exc:
            raise OrbitError(str(exc), code="command_failed", status_code=502) from exc
    Environment.objects.filter(pk=env.pk).update(status=Environment.Status.STOPPED)
    record("environment.stopped", f"{request.user.display_name} stopped {env} (data kept)", actor=request.user, target=env, project_id=env.project_id, level="warning")
    return Response({"ok": True})


def _promotion_pair(request, pk, source_id):
    from . import promotion

    target = Environment.objects.select_related("server", "project", "current_deployment").filter(pk=pk).first()
    if target is None:
        raise OrbitError("No such environment.", code="not_found", status_code=404)
    sources = promotion.sources_for(target)
    if source_id in (None, ""):
        # Default: a staging/preview copy first, the most recently deployed one.
        ranked = sorted(sources, key=lambda e: (e.kind == Environment.Kind.PRODUCTION, -(e.current_deployment.finished_at or e.created_at).timestamp()))
        source = ranked[0] if ranked else None
    else:
        source = next((e for e in sources if str(e.pk) == str(source_id)), None)
        if source is None:
            raise OrbitError("That environment has no version online to promote.", code="nothing_live")
    return target, source, sources


@api_view(["GET"])
def promotion_preview(request, pk):
    """What “promote” would put live on this environment: the source's version, the gap, what to fix first."""
    from . import promotion

    target, source, sources = _promotion_pair(request, pk, request.query_params.get("source"))
    choices = [{"id": e.pk, "name": e.name, "kind": e.kind, "commit_sha": e.current_deployment.commit_sha} for e in sources]
    return Response({"sources": choices, "plan": promotion.plan(target, source) if source else None})


@api_view(["POST"])
def promote_environment(request, pk):
    """Deploys the source environment's live commit to this one. Production needs an admin."""
    from . import promotion

    target, source, _ = _promotion_pair(request, pk, request.data.get("source"))
    if source is None:
        raise OrbitError("No other environment has a version online to promote.", code="nothing_live")
    if target.kind == Environment.Kind.PRODUCTION and not request.user.has_role(Role.ADMIN):
        raise OrbitError("Only an admin can promote a version to production.", code="forbidden", status_code=403)
    if request.data.get("confirm") != target.slug:
        raise OrbitError(f"Type “{target.slug}” to confirm.", code="confirm_required")
    plan = promotion.plan(target, source)
    if plan["same_version"] and not request.data.get("force"):
        raise OrbitError(f"{target.name} already runs this version.", code="same_version", status_code=409)
    if not request.data.get("force"):
        from apps.projects.checks import blocking, preflight

        problems = blocking(preflight(target))
        if plan["missing_variables"]:
            problems.append({"title": plan["warnings"][0]["title"], "detail": ", ".join(plan["missing_variables"])})
        if problems:
            lines = [f"• {p['title']}" + (f": {p['detail']}" if p["detail"] else "") for p in problems]
            raise OrbitError(f"Fix {'this' if len(problems) == 1 else f'these {len(problems)} things'} first:\n" + "\n".join(lines), code="preflight_failed")
    version = source.current_deployment
    deployment = create_deployment(
        target, trigger=Deployment.Trigger.PROMOTE, actor=request.user, sha=version.commit_sha,
        message=f"Promoted from {source.name} #{version.number}: {version.commit_message}"[:300],
        author=version.commit_author, promoted_from=version,
    )
    record(
        "deployment.promoted", f"{request.user.display_name} promoted {source.name} #{version.number} ({version.commit_sha[:7]}) to {target}",
        actor=request.user, target=deployment, project_id=target.project_id, link=f"/deployments/{deployment.pk}",
        level="warning" if target.kind == Environment.Kind.PRODUCTION else "info",
    )
    return Response(DeploymentSerializer(deployment).data, status=status.HTTP_201_CREATED)
