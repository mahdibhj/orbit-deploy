"""The push script's doors (`/api/v1/hooks/reference/<token>/...`, published by the proxy like the CI deploy hook).

    POST blobs            {"blobs": [sha256...], "version": "..."}  -> presigned PUT URLs for what storage lacks (+ the manifest)
    POST releases         {"version", "note", "source"}             -> the release, once everything is in storage; applied where `auto` is on
    GET  releases/<id>/                                             -> where it has been applied (the script's --wait)

The token is the project's reference token (Project > Reference data), stored hashed; no session, no cookie."""

from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.deployments.hooks import HookThrottle
from config.exceptions import OrbitError

from . import services
from .models import ReferenceRelease

MAX_BLOBS_PER_CALL = 2000


def _project(token):
    project = services.project_for_token(token)
    if project is None:
        raise OrbitError("Not found.", code="not_found", status_code=404)
    return project


def _sync(sync):
    return {"id": sync.pk, "environment": sync.environment.slug, "status": sync.status, "error": sync.error[:500], "result": sync.result}


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([HookThrottle])
def blobs(request, token):
    project = _project(token)
    shas = request.data.get("blobs") or []
    if not isinstance(shas, list) or len(shas) > MAX_BLOBS_PER_CALL:
        raise OrbitError(f"Send at most {MAX_BLOBS_PER_CALL} sha256 per call.", code="invalid")
    return Response(services.prepare_upload(project, shas, version=request.data.get("version") or None))


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([HookThrottle])
def releases(request, token):
    project = _project(token)
    release, syncs = services.publish(
        project, str(request.data.get("version") or ""), note=str(request.data.get("note") or ""),
        source=str(request.data.get("source") or request.META.get("REMOTE_ADDR", "")),
    )
    return Response({"id": release.pk, "version": release.version, "syncs": [_sync(s) for s in syncs]}, status=201)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([HookThrottle])
def release_status(request, token, release_id):
    project = _project(token)
    release = ReferenceRelease.objects.filter(pk=release_id, project=project).first()
    if release is None:
        raise OrbitError("Not found.", code="not_found", status_code=404)
    latest = {}
    for sync in release.syncs.select_related("environment").order_by("created_at", "pk"):
        latest[sync.environment_id] = sync
    return Response({"id": release.pk, "version": release.version, "syncs": [_sync(s) for s in latest.values()]})
