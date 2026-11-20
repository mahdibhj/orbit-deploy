from croniter import croniter
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.accounts.permissions import require_role
from apps.audit.journal import record
from apps.projects.models import Environment
from config.exceptions import OrbitError

from . import services, tasks
from .models import PROVIDER_ENDPOINTS, Backup, BackupPolicy, Restore, StorageTarget


class StorageTargetSerializer(serializers.ModelSerializer):
    access_key = serializers.CharField(write_only=True, required=False)
    secret_key = serializers.CharField(write_only=True, required=False)
    provider_label = serializers.CharField(source="get_provider_display", read_only=True)
    in_use = serializers.SerializerMethodField()

    class Meta:
        model = StorageTarget
        fields = ["id", "name", "provider", "provider_label", "endpoint_url", "region", "bucket", "prefix", "access_key", "secret_key", "created_at", "verified_at", "in_use"]
        read_only_fields = ["created_at", "verified_at"]

    def get_in_use(self, obj):
        return obj.policies.count()

    def validate(self, attrs):
        if self.instance is None and not (attrs.get("access_key") and attrs.get("secret_key")):
            raise serializers.ValidationError({"access_key": ["Paste the access key and the secret key."]})
        if attrs.get("provider", "aws") not in ("aws",) and not attrs.get("endpoint_url") and not (self.instance and self.instance.endpoint_url):
            raise serializers.ValidationError({"endpoint_url": ["This provider needs its endpoint URL."]})
        candidate = StorageTarget(**{**({f.name: getattr(self.instance, f.name) for f in StorageTarget._meta.fields} if self.instance else {}), **attrs})
        try:
            services.verify_target(candidate)
        except ValueError as exc:
            raise serializers.ValidationError({"bucket": [str(exc)]}) from exc
        attrs["verified_at"] = timezone.now()
        return attrs


class StorageTargetViewSet(viewsets.ModelViewSet):
    queryset = StorageTarget.objects.all()
    serializer_class = StorageTargetSerializer
    write_role = Role.ADMIN

    def list(self, request, *args, **kwargs):
        providers = {k: {"label": v[0], "endpoint": v[1]} for k, v in PROVIDER_ENDPOINTS.items()}
        return Response({"targets": StorageTargetSerializer(self.get_queryset(), many=True).data, "providers": providers})

    def perform_create(self, serializer):
        target = serializer.save()
        # The first off-site target becomes the destination of every policy that had none.
        attached = BackupPolicy.objects.filter(target__isnull=True).update(target=target)
        record("storage.added", f"{self.request.user.display_name} added backup storage {target.name}" + (f" (now used by {attached} environment(s))" if attached else ""), actor=self.request.user, target=target, level="success")


class PolicySerializer(serializers.ModelSerializer):
    target_name = serializers.CharField(source="target.name", read_only=True, default=None)

    class Meta:
        model = BackupPolicy
        fields = [
            "id", "environment", "enabled", "schedule", "retention_days", "keep_local", "target", "target_name",
            "include_database", "db_service", "db_user_var", "db_name_var", "volume_paths", "next_run_at", "last_run_at",
        ]
        read_only_fields = ["environment", "next_run_at", "last_run_at"]

    def validate_schedule(self, value):
        if not croniter.is_valid(value):
            raise serializers.ValidationError("Not a valid cron expression (e.g. “15 3 * * *” = every day at 03:15 UTC).")
        return value

    def validate_volume_paths(self, value):
        if any(not isinstance(p, str) or p.startswith("/") or ".." in p for p in value):
            raise serializers.ValidationError("Paths relative to the project folder, like volumes/media.")
        return value


class BackupSerializer(serializers.ModelSerializer):
    environment_name = serializers.CharField(source="environment.__str__", read_only=True)
    trigger_label = serializers.CharField(source="get_trigger_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Backup
        fields = ["id", "environment", "environment_name", "status", "trigger", "trigger_label", "started_at", "finished_at", "size_bytes", "files", "offsite", "error", "created_by_name"]

    def get_created_by_name(self, obj):
        return obj.created_by.display_name if obj.created_by_id else None


class RestoreSerializer(serializers.ModelSerializer):
    class Meta:
        model = Restore
        fields = ["id", "backup", "status", "restore_database", "restore_volumes", "safety_backup", "started_at", "finished_at", "log", "error"]


@api_view(["GET", "PATCH"])
def policy(request, environment_id):
    env = Environment.objects.select_related("project").filter(pk=environment_id).first()
    if env is None:
        raise OrbitError("No such environment.", code="not_found", status_code=404)
    current = services.default_policy(env)
    if request.method == "PATCH":
        if not request.user.has_role(Role.ADMIN):
            raise OrbitError("Only an admin can change backup settings.", code="forbidden", status_code=403)
        serializer = PolicySerializer(current, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        current = serializer.save()
        current.next_run_at = services.next_run(current.schedule)
        current.save(update_fields=["next_run_at"])
        record("backup.policy_changed", f"{request.user.display_name} changed the backup settings of {env}", actor=request.user, target=env, project_id=env.project_id)
    return Response(PolicySerializer(current).data)


@api_view(["GET"])
def backup_list(request):
    qs = Backup.objects.select_related("environment__project", "created_by")
    if env := request.query_params.get("environment"):
        qs = qs.filter(environment_id=env)
    if project := request.query_params.get("project"):
        qs = qs.filter(environment__project_id=project)
    limit = min(int(request.query_params.get("limit", 50)), 200)
    return Response(BackupSerializer(qs[:limit], many=True).data)


@api_view(["GET"])
def backup_detail(request, pk):
    backup = Backup.objects.filter(pk=pk).first()
    if backup is None:
        raise OrbitError("No such backup.", code="not_found", status_code=404)
    return Response({**BackupSerializer(backup).data, "log": backup.log, "restores": RestoreSerializer(backup.restores.all(), many=True).data})


@api_view(["POST"])
@permission_classes([require_role(Role.DEVELOPER)])
def backup_create(request, environment_id):
    env = Environment.objects.select_related("server", "project").filter(pk=environment_id).first()
    if env is None or env.server is None:
        raise OrbitError("This environment has no server.", code="no_server", status_code=404)
    if not env.current_deployment_id:
        raise OrbitError("Deploy this environment once before backing it up: there is no data yet.", code="not_deployed")
    record("backup.requested", f"{request.user.display_name} started a backup of {env}", actor=request.user, target=env, project_id=env.project_id)
    tasks.run_backup.delay(env.pk, "manual", request.user.pk)
    return Response(status=status.HTTP_202_ACCEPTED)


@api_view(["POST"])
@permission_classes([require_role(Role.ADMIN)])
def backup_restore(request, pk):
    backup = Backup.objects.select_related("environment").filter(pk=pk, status=Backup.Status.SUCCEEDED).first()
    if backup is None:
        raise OrbitError("Only a successful backup can be restored.", code="invalid")
    env = backup.environment
    if request.data.get("confirm") != env.slug:
        raise OrbitError(f"Type “{env.slug}” to confirm: the current data of {env} will be replaced.", code="confirm_required")
    if Restore.objects.filter(backup__environment=env, status=Restore.Status.RUNNING).exists():
        raise OrbitError("A restore of this environment is already running.", code="busy", status_code=409)
    restore = Restore.objects.create(
        backup=backup, created_by=request.user,
        restore_database=bool(request.data.get("database", True)), restore_volumes=bool(request.data.get("volumes", True)),
    )
    record("backup.restore_started", f"{request.user.display_name} is restoring {env} from {backup.started_at:%Y-%m-%d %H:%M} UTC", actor=request.user, target=restore, project_id=env.project_id, level="warning")
    tasks.run_restore.delay(restore.pk)
    return Response(RestoreSerializer(restore).data, status=status.HTTP_202_ACCEPTED)


@api_view(["POST"])
@permission_classes([require_role(Role.ADMIN)])
def backup_download(request, pk):
    backup = Backup.objects.select_related("environment__backup_policy__target").filter(pk=pk).first()
    name = request.data.get("file")
    f = next((f for f in (backup.files if backup else []) if f["name"] == name), None)
    target = backup.environment.backup_policy.target if backup and hasattr(backup.environment, "backup_policy") else None
    if f is None or not f.get("remote_key") or target is None:
        raise OrbitError("This file has no off-site copy to download.", code="not_offsite")
    record("backup.downloaded", f"{request.user.display_name} downloaded {name} of {backup.environment}", actor=request.user, target=backup, project_id=backup.environment.project_id, level="warning")
    return Response({"url": services.presigned_url(target, f["remote_key"]), "expires_in": 900})
