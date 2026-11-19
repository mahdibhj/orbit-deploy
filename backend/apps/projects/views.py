from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.accounts.permissions import require_role
from apps.accounts.services import client_ip
from apps.audit.journal import record
from apps.providers.drivers import ProviderError
from apps.providers.models import CloudAccount
from apps.servers.models import DEFAULT_FIREWALL, Server
from config.exceptions import OrbitError

from . import checks, ci, envfill, templates
from .git import GitError, ensure_deploy_key, ls_remote, probe, to_ssh_url
from .models import Environment, Project, Variable
from .serializers import (
    EnvironmentSerializer,
    ProjectSerializer,
    VariableSerializer,
    VariableWriteSerializer,
)


@api_view(["GET"])
def template_list(request):
    return Response([{"id": k, **{f: v[f] for f in ("label", "description", "compose_files", "health_path", "env_example", "icon")}} for k, v in templates.TEMPLATES.items()])


@api_view(["POST"])
def env_preview(request):
    """The wizard's "paste your .env.production.example" step: what Orbit would fill, generate, or still needs."""
    text = request.data.get("text", "")
    if len(text) > 100_000:
        raise OrbitError("This file is too large to be an env file.", code="too_large")
    rows = envfill.fill(text, domain=(request.data.get("domain") or "").strip().lower(), email=request.user.email, ip=client_ip(request) or "")
    return Response({"rows": rows})


class ProjectViewSet(viewsets.ModelViewSet):
    queryset = Project.objects.prefetch_related("environments__server", "environments__current_deployment")
    serializer_class = ProjectSerializer
    action_roles = {"destroy": Role.ADMIN, "rotate_secrets": Role.ADMIN, "create": Role.DEVELOPER}

    def perform_create(self, serializer):
        project = serializer.save(created_by=self.request.user)
        record("project.created", f"{self.request.user.display_name} created project {project.name}", actor=self.request.user, target=project, project_id=project.id)

    def destroy(self, request, *args, **kwargs):
        project = self.get_object()
        if request.query_params.get("confirm") != project.slug:
            raise OrbitError("Type the project's slug to confirm.", code="confirm_required")
        record("project.deleted", f"{request.user.display_name} deleted project {project.name} (containers on the servers were left running)", actor=request.user, target=project, level="warning")
        project.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["post"], url_path="probe-repo")
    def probe_repo(self, request):
        """The wizard asks before creating anything: is this HTTPS repository public? If not, it switches to SSH."""
        url = (request.data.get("repo_url") or "").strip()
        if not url.startswith("https://"):
            return Response({"visibility": "ssh", "ssh_url": url})
        return Response({"visibility": probe(url), "ssh_url": to_ssh_url(url)})

    @action(detail=True, methods=["post"], url_path="use-ssh")
    def use_ssh(self, request, pk=None):
        """A private repository given as https://: clone it over SSH with a read-only deploy key instead."""
        project = self.get_object()
        ssh_url = to_ssh_url(project.repo_url)
        if ssh_url == project.repo_url and not project.uses_ssh_git:
            raise OrbitError("Orbit cannot turn this URL into an SSH one. Enter git@host:owner/repo.git yourself.", code="invalid")
        project.repo_url = ssh_url
        project.save(update_fields=["repo_url"])
        ensure_deploy_key(project)
        record("project.repo_ssh", f"{request.user.display_name} switched {project.name} to SSH with a deploy key", actor=request.user, target=project, project_id=project.id)
        return Response(ProjectSerializer(project, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="check-repo")
    def check_repo(self, request, pk=None):
        project = self.get_object()
        try:
            result = ls_remote(project)
        except GitError as exc:
            raise OrbitError(str(exc), code="repo_unreachable") from exc
        return Response({"ok": True, **result, "deploy_key": project.deploy_key_public})

    @action(detail=True, methods=["get"])
    def ci(self, request, pk=None):
        project = self.get_object()
        return Response(
            {
                "webhook_url": f"{settings.PUBLIC_URL}/api/v1/hooks/git/{project.id}/",
                "webhook_secret": project.webhook_secret,
                "deploy_hook_url": f"{settings.PUBLIC_URL}/api/v1/hooks/deploy/{project.deploy_hook_token}",
                "deploy_key": project.deploy_key_public,
                "uses_ssh_git": project.uses_ssh_git,
                "workflow": ci.workflow(project),
            }
        )

    @action(detail=True, methods=["post"], url_path="rotate-secrets")
    def rotate_secrets(self, request, pk=None):
        project = self.get_object()
        project.rotate_hook_secrets()
        project.save(update_fields=["webhook_secret", "deploy_hook_token", "deploy_hook_hash"])
        record("project.secrets_rotated", f"{request.user.display_name} rotated the webhook and deploy-hook secrets of {project.name}", actor=request.user, target=project, project_id=project.id, level="warning")
        return self.ci(request, pk)


class EnvironmentViewSet(viewsets.ModelViewSet):
    serializer_class = EnvironmentSerializer
    action_roles = {"destroy": Role.ADMIN, "env_file": Role.ADMIN}
    # "put" is for the variables action (bulk save); a full PUT of an environment behaves like PATCH's validation.
    http_method_names = ["get", "post", "put", "patch", "delete"]

    def get_queryset(self):
        qs = Environment.objects.select_related("project", "server", "current_deployment")
        if project := self.request.query_params.get("project"):
            qs = qs.filter(project_id=project)
        return qs

    def perform_create(self, serializer):
        env = serializer.save()
        record("environment.created", f"{self.request.user.display_name} added environment {env.name} to {env.project.name}", actor=self.request.user, target=env, project_id=env.project_id)

    def perform_destroy(self, instance):
        record("environment.deleted", f"{self.request.user.display_name} deleted environment {instance}", actor=self.request.user, target=instance, project_id=instance.project_id, level="warning")
        instance.delete()

    @action(detail=True, methods=["get", "put"])
    def variables(self, request, pk=None):
        env = self.get_object()
        if request.method == "PUT":
            upserts = VariableWriteSerializer(data=request.data.get("upsert", []), many=True)
            upserts.is_valid(raise_exception=True)
            deletes = [str(k) for k in request.data.get("delete", [])]
            with transaction.atomic():
                for item in upserts.validated_data:
                    var, created = Variable.objects.get_or_create(environment=env, key=item["key"])
                    if "value" in item:
                        var.value = item["value"]
                    var.is_secret = item.get("is_secret", var.is_secret if not created else envfill.is_secret(var.key, var.value or ""))
                    var.source = item.get("source", Variable.Source.MANUAL if "value" in item else var.source)
                    var.save()
                Variable.objects.filter(environment=env, key__in=deletes).delete()
            changed = [i["key"] for i in upserts.validated_data]
            if changed or deletes:
                record("variables.changed", f"{request.user.display_name} changed {len(changed) + len(deletes)} variable(s) of {env}", actor=request.user, target=env, project_id=env.project_id, keys=changed + deletes)
        return Response(VariableSerializer(env.variables.all(), many=True).data)

    @action(detail=True, methods=["post"], url_path="variables/reveal")
    def reveal(self, request, pk=None):
        env = self.get_object()
        var = env.variables.filter(key=request.data.get("key", "")).first()
        if var is None:
            raise OrbitError("No such variable.", code="not_found", status_code=404)
        if var.is_secret:
            record("variables.revealed", f"{request.user.display_name} revealed {var.key} of {env}", actor=request.user, target=env, project_id=env.project_id)
        return Response({"key": var.key, "value": var.value})

    @action(detail=True, methods=["post"], url_path="variables/import")
    def import_variables(self, request, pk=None):
        env = self.get_object()
        replace = bool(request.data.get("replace"))
        # Replacing keeps the secrets Orbit generated (a new database password would lock the app out of its data).
        existing = {v.key: v.value for v in env.variables.all() if not replace or v.source == Variable.Source.GENERATED}
        rows = envfill.fill(request.data.get("text", ""), domain=env.domain, email=request.user.email, ip=client_ip(request) or "", existing=existing)
        source = {"generated": Variable.Source.GENERATED, "derived": Variable.Source.DERIVED}
        with transaction.atomic():
            for row in rows:
                if row["status"] == "existing":
                    continue
                Variable.objects.update_or_create(
                    environment=env, key=row["key"],
                    defaults={"value": row["value"], "is_secret": row["is_secret"], "source": source.get(row["status"], Variable.Source.IMPORTED)},
                )
        record("variables.imported", f"{request.user.display_name} imported {len(rows)} variable(s) into {env}", actor=request.user, target=env, project_id=env.project_id)
        return Response({"rows": [{**r, "value": None if r["is_secret"] else r["value"]} for r in rows]})

    @action(detail=True, methods=["get"], url_path="env-file")
    def env_file(self, request, pk=None):
        env = self.get_object()
        record("variables.exported", f"{request.user.display_name} downloaded the .env of {env}", actor=request.user, target=env, project_id=env.project_id, level="warning")
        response = HttpResponse(env.as_env_file(), content_type="text/plain; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{env.project.slug}-{env.slug}.env"'
        return response

    @action(detail=True, methods=["get"])
    def preflight(self, request, pk=None):
        return Response(checks.preflight(self.get_object()))

    @action(detail=True, methods=["post"])
    def dns(self, request, pk=None):
        env = self.get_object()
        if not env.domain or env.server is None:
            raise OrbitError("Set a domain and a server first.", code="invalid")
        if env.server.simulated:
            ok, detail = True, f"Demo server: {env.domain} is considered to point to {env.server.ipv4}."
        else:
            ok, detail = checks.dns_points_to(env.domain, env.server)
        Environment.objects.filter(pk=env.pk).update(dns_ok=ok, dns_checked_at=timezone.now())
        return Response({"ok": ok, "detail": detail, "expected": env.server.ipv4})


# --- The one-shot launch the wizard posts ------------------------------------------------------------------------------

class LaunchSerializer(serializers.Serializer):
    account = serializers.IntegerField(required=False, allow_null=True)
    server = serializers.IntegerField(required=False, allow_null=True)
    new_server = serializers.DictField(required=False)
    project = serializers.DictField()
    environment = serializers.DictField()
    variables = serializers.ListField(child=serializers.DictField(), required=False)
    deploy = serializers.BooleanField(default=True)


@api_view(["POST"])
@permission_classes([require_role(Role.ADMIN)])
def launch(request):
    """Everything the wizard collected, created in one transaction: the server (if new), the project, its first
    environment and variables, a backup policy, then provisioning and a first deployment queued behind it."""
    from apps.backups.services import default_policy
    from apps.deployments.services import create_deployment
    from apps.servers import tasks as server_tasks
    from apps.servers.serializers import CreateServerSerializer

    payload = LaunchSerializer(data=request.data)
    payload.is_valid(raise_exception=True)
    data = payload.validated_data

    with transaction.atomic():
        server = None
        if data.get("server"):
            server = Server.objects.filter(pk=data["server"]).exclude(status=Server.Status.DELETED).first()
            if server is None:
                raise OrbitError("That server no longer exists.", code="not_found", status_code=404)
        elif data.get("new_server"):
            spec = CreateServerSerializer(data={**data["new_server"], "account": data.get("account")})
            spec.is_valid(raise_exception=True)
            s = spec.validated_data
            if s.get("account"):
                account = CloudAccount.objects.filter(pk=s["account"]).first()
                if account is None:
                    raise OrbitError("Unknown cloud account.", code="not_found", status_code=404)
                try:
                    size = next((z for z in account.driver().sizes(s["region"]) if z.id == s["size"]), None)
                except ProviderError as exc:
                    raise OrbitError(str(exc), code="provider_error", status_code=502) from exc
                if size is None:
                    raise OrbitError("This size is not available in that region.", code="invalid")
                server = Server.objects.create(
                    name=s["name"], provider=account.kind, account=account, region=s["region"], size=size.id, vcpus=size.vcpus,
                    memory_gb=size.memory_gb, disk_gb=size.disk_gb, price_monthly=size.price_monthly, firewall=DEFAULT_FIREWALL,
                    status=Server.Status.PROVISIONING, status_message="Creating the machine", created_by=request.user,
                )
            else:
                server = Server.objects.create(
                    name=s["name"], provider=Server.Provider.CUSTOM, ipv4=s["ipv4"], ssh_user=s["ssh_user"], ssh_port=s["ssh_port"],
                    firewall=DEFAULT_FIREWALL, status=Server.Status.BOOTSTRAPPING, status_message="Connecting over SSH", created_by=request.user,
                )

        if data["project"].get("id"):
            # Created earlier in the wizard (a private repository needed its deploy key before launch).
            project = Project.objects.filter(pk=data["project"]["id"]).first()
            if project is None:
                raise OrbitError("That project no longer exists.", code="not_found", status_code=404)
        else:
            project_serializer = ProjectSerializer(data=data["project"])
            project_serializer.is_valid(raise_exception=True)
            project = project_serializer.save(created_by=request.user)

        template = templates.get(project.template)
        env_data = {
            "project": project.pk,
            "name": data["environment"].get("name") or "Production",
            "kind": data["environment"].get("kind") or "production",
            "server": server.pk if server else None,
            "branch": data["environment"].get("branch") or project.default_branch,
            "domain": data["environment"].get("domain") or "",
            "ci_mode": data["environment"].get("ci_mode") or Environment.CIMode.ORBIT,
            "health_path": data["environment"].get("health_path") or template["health_path"],
            "test_command": data["environment"].get("test_command", ""),
        }
        env_serializer = EnvironmentSerializer(data=env_data)
        env_serializer.is_valid(raise_exception=True)
        env = env_serializer.save()

        for item in data.get("variables", []):
            key = str(item.get("key", "")).strip()
            if not key:
                continue
            value = str(item.get("value", ""))
            Variable.objects.update_or_create(
                environment=env, key=key,
                defaults={"value": value, "is_secret": bool(item.get("is_secret", envfill.is_secret(key, value))), "source": item.get("source") or Variable.Source.IMPORTED},
            )
        default_policy(env)

        # Still inside the transaction: if anything above fails, nothing exists (no half-launched project). The
        # Celery work is queued on commit, provisioning first, so the deployment finds its server row.
        if server is not None and server.status == Server.Status.PROVISIONING and not server.provider_id:
            transaction.on_commit(lambda: server_tasks.provision_server.delay(server.pk))
        elif server is not None and server.provider == Server.Provider.CUSTOM and server.status == Server.Status.BOOTSTRAPPING:
            transaction.on_commit(lambda: server_tasks.bootstrap_server.delay(server.pk))
        deployment = None
        if data["deploy"] and server is not None:
            deployment = create_deployment(env, trigger="manual", actor=request.user, message="First deployment")

    record("project.launched", f"{request.user.display_name} launched {project.name} ({env.name})", actor=request.user, target=project, project_id=project.id, level="success")
    return Response({"project": project.id, "environment": env.id, "server": server.id if server else None, "deployment": deployment.id if deployment else None}, status=status.HTTP_201_CREATED)


# --- Dashboard ---------------------------------------------------------------------------------------------------------

@api_view(["GET"])
def overview(request):
    from apps.audit.journal import serialize
    from apps.audit.models import Event
    from apps.backups.models import Backup, BackupPolicy
    from apps.deployments.models import Deployment
    from apps.deployments.serializers import DeploymentListSerializer

    servers = Server.objects.exclude(status=Server.Status.DELETED)
    environments = Environment.objects.select_related("project", "server")
    since = timezone.now() - timedelta(days=7)
    deployments_week = Deployment.objects.filter(created_at__gte=since)
    finished = deployments_week.filter(status__in=["succeeded", "failed", "rolled_back"])
    success_rate = round(100 * finished.filter(status="succeeded").count() / finished.count()) if finished.count() else None

    warnings = []
    for env in environments.filter(kind="production"):
        policy = BackupPolicy.objects.filter(environment=env).first()
        if policy is None or not policy.enabled:
            warnings.append({"level": "error", "title": f"{env} has no backups", "link": f"/projects/{env.project_id}?env={env.id}&tab=backups"})
        elif policy.target_id is None:
            warnings.append({"level": "warning", "title": f"Backups of {env} stay on its server", "detail": "A backup on the same disk dies with it: add off-site storage.", "link": "/infrastructure?tab=storage"})
        if env.status == Environment.Status.FAILED:
            warnings.append({"level": "error", "title": f"Last deployment of {env} failed", "link": f"/projects/{env.project_id}?env={env.id}"})
    for server in servers.filter(status__in=[Server.Status.UNREACHABLE, Server.Status.ERROR]):
        warnings.append({"level": "error", "title": f"Server {server.name}: {server.get_status_display().lower()}", "detail": server.status_message, "link": f"/servers/{server.pk}"})
    if not request.user.totp_enabled:
        warnings.append({"level": "warning", "title": "Turn on two-factor authentication", "detail": "Orbit holds the keys to your servers.", "link": "/settings?tab=security"})

    failed_backups = Backup.objects.filter(started_at__gte=since, status="failed").count()
    return Response(
        {
            "counts": {
                "projects": Project.objects.count(),
                "environments": environments.count(),
                "live": environments.filter(status=Environment.Status.LIVE).count(),
                "servers": servers.count(),
                "servers_ready": servers.filter(status=Server.Status.READY).count(),
                "deployments_week": deployments_week.count(),
                "success_rate": success_rate,
                "backups_week": Backup.objects.filter(started_at__gte=since, status="succeeded").count(),
                "failed_backups_week": failed_backups,
            },
            "monthly_cost": float(servers.aggregate(total=Sum("price_monthly"))["total"] or 0),
            "getting_started": {
                "provider": CloudAccount.objects.exists() or Server.objects.filter(provider=Server.Provider.CUSTOM).exists(),
                "server": servers.exists(),
                "project": Project.objects.exists(),
                "deployed": Deployment.objects.filter(status="succeeded").exists(),
                "backups": BackupPolicy.objects.filter(enabled=True, target__isnull=False).exists(),
                "team": request.user.__class__.objects.count() > 1,
            },
            "warnings": warnings[:8],
            "environments": EnvironmentSerializer(environments[:12], many=True).data,
            "recent_deployments": DeploymentListSerializer(Deployment.objects.select_related("environment__project", "created_by")[:8], many=True).data,
            "activity": [serialize(e) for e in Event.objects.select_related("actor")[:10]],
        }
    )
