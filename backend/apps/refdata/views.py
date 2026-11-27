from django.conf import settings
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.accounts.permissions import require_role
from apps.audit.journal import record
from apps.backups.models import StorageTarget
from apps.projects.models import Environment, Project
from config.exceptions import OrbitError

from . import services
from .models import ReferenceRelease, ReferenceSync


class ReleaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReferenceRelease
        fields = ["id", "version", "rows", "files", "size_bytes", "note", "source", "created_at"]


class SyncSerializer(serializers.ModelSerializer):
    environment_name = serializers.CharField(source="environment.name", read_only=True)
    version = serializers.CharField(source="release.version", read_only=True)
    trigger_label = serializers.CharField(source="get_trigger_display", read_only=True)

    class Meta:
        model = ReferenceSync
        fields = ["id", "environment", "environment_name", "release", "version", "trigger", "trigger_label", "status", "result", "error",
                  "created_at", "started_at", "finished_at"]


def _project(pk) -> Project:
    project = Project.objects.filter(pk=pk).first()
    if project is None:
        raise OrbitError("No such project.", code="not_found", status_code=404)
    return project


@api_view(["GET", "PATCH"])
def project_reference(request, pk):
    project = _project(pk)
    config = services.config_for(project)
    if request.method == "PATCH":
        if not request.user.has_role(Role.ADMIN):
            raise OrbitError("Only an admin can change where reference data is stored.", code="forbidden", status_code=403)
        storage = request.data.get("storage")
        config.storage = StorageTarget.objects.filter(pk=storage).first() if storage else None
        config.save(update_fields=["storage"])
    latest = services.latest_release(project)
    envs = []
    for env in project.environments.select_related("server").order_by("created_at"):
        state = services.env_state(env)
        last = env.reference_syncs.select_related("release", "environment").first()
        envs.append({
            "id": env.id, "name": env.name, "slug": env.slug, "auto": state.auto,
            "applied_version": state.applied.version if state.applied_id else None, "applied_at": state.applied_at,
            "up_to_date": bool(latest and state.applied_id == latest.pk), "deployed": bool(env.current_deployment_id),
            "last_sync": SyncSerializer(last).data if last else None,
        })
    try:
        target = services.storage_for(project)
    except OrbitError:
        target = None
    return Response({
        "supported": bool(services.spec(project)),
        "orbit_url": settings.PUBLIC_URL,
        "storage": {"id": target.id, "name": target.name, "bucket": target.bucket} if target else None,
        "storage_choice": config.storage_id,
        "token": config.token if request.user.has_role(Role.ADMIN) else None,
        "releases": ReleaseSerializer(project.reference_releases.all()[:15], many=True).data,
        "environments": envs,
        "syncs": SyncSerializer(ReferenceSync.objects.filter(environment__project=project).select_related("environment", "release")[:20], many=True).data,
    })


@api_view(["POST"])
@permission_classes([require_role(Role.ADMIN)])
def rotate_token(request, pk):
    project = _project(pk)
    config = services.config_for(project)
    config.rotate_token()
    config.save(update_fields=["token", "token_hash"])
    record("reference.token_rotated", f"{request.user.display_name} replaced the reference-data push token of {project.name}",
           actor=request.user, target=project, project_id=project.id, level="warning")
    return Response({"token": config.token})


@api_view(["PATCH"])
@permission_classes([require_role(Role.ADMIN)])
def environment_reference(request, pk):
    env = Environment.objects.filter(pk=pk).first()
    if env is None:
        raise OrbitError("No such environment.", code="not_found", status_code=404)
    state = services.env_state(env)
    if "auto" in request.data:
        state.auto = bool(request.data["auto"])
        state.save(update_fields=["auto"])
        record("reference.auto_changed", f"{request.user.display_name} turned automatic reference data {'on' if state.auto else 'off'} for {env}",
               actor=request.user, target=env, project_id=env.project_id)
    return Response({"auto": state.auto})


@api_view(["POST"])
@permission_classes([require_role(Role.DEVELOPER)])
def environment_sync(request, pk):
    env = Environment.objects.select_related("project", "server").filter(pk=pk).first()
    if env is None or env.server is None:
        raise OrbitError("This environment has no server.", code="no_server", status_code=404)
    if not env.current_deployment_id:
        raise OrbitError("Deploy this environment first: the import runs inside the application.", code="not_deployed")
    release_id = request.data.get("release")
    release = ReferenceRelease.objects.filter(pk=release_id, project=env.project).first() if release_id else services.latest_release(env.project)
    if release is None:
        raise OrbitError("No reference data has been pushed for this project yet.", code="no_release")
    sync = services.start_sync(env, release, trigger=ReferenceSync.Trigger.MANUAL, actor=request.user)
    record("reference.sync_requested", f"{request.user.display_name} is applying reference data {release.version} to {env}",
           actor=request.user, target=sync, project_id=env.project_id)
    sync.refresh_from_db()
    return Response(SyncSerializer(sync).data, status=status.HTTP_202_ACCEPTED)


@api_view(["GET"])
def sync_detail(request, pk):
    sync = ReferenceSync.objects.select_related("environment", "release").filter(pk=pk).first()
    if sync is None:
        raise OrbitError("No such sync.", code="not_found", status_code=404)
    return Response({**SyncSerializer(sync).data, "log": sync.log})
