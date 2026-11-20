"""The doors the outside world knocks on. These are the only API paths the proxy publishes (`/api/v1/hooks/`).

- `git/<project>/`: GitHub (X-Hub-Signature-256, HMAC of the body) and GitLab (X-Gitlab-Token) push webhooks.
- `deploy/<token>`: the CI deploy hook (GitHub Actions calls it once the tests pass), plus a status poll.

The secret is either a signature over the body or a long random token in the path (stored hashed, compared in constant
time); no session, no cookie. Every answer is deliberately terse."""

import hashlib
import hmac
import json

from django.conf import settings
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.projects.models import Environment, Project

from .models import Deployment
from .services import create_deployment


class HookThrottle(ScopedRateThrottle):
    scope = "hooks"


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([HookThrottle])
def git_webhook(request, project_id):
    project = Project.objects.filter(pk=project_id).first()
    if project is None or not project.webhook_secret:
        return Response({"detail": "Not found."}, status=404)
    body = request.body

    if "HTTP_X_GITHUB_EVENT" in request.META:
        expected = "sha256=" + hmac.new(project.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, request.META.get("HTTP_X_HUB_SIGNATURE_256", "")):
            return Response({"detail": "Bad signature."}, status=401)
        event = request.META["HTTP_X_GITHUB_EVENT"]
        if event == "ping":
            return Response({"ok": True, "message": "Orbit received the ping. Pushes will deploy."})
        if event != "push":
            return Response({"ignored": event})
        payload = json.loads(body or b"{}")
        sha = payload.get("after", "")
        head = payload.get("head_commit") or {}
        message, author = head.get("message", ""), (head.get("author") or {}).get("name", "")
    elif "HTTP_X_GITLAB_EVENT" in request.META:
        if not hmac.compare_digest(project.webhook_secret, request.META.get("HTTP_X_GITLAB_TOKEN", "")):
            return Response({"detail": "Bad token."}, status=401)
        if request.META["HTTP_X_GITLAB_EVENT"] != "Push Hook":
            return Response({"ignored": request.META["HTTP_X_GITLAB_EVENT"]})
        payload = json.loads(body or b"{}")
        sha = payload.get("checkout_sha") or payload.get("after", "")
        commits = payload.get("commits") or [{}]
        message, author = commits[-1].get("message", ""), (commits[-1].get("author") or {}).get("name", "")
    else:
        return Response({"detail": "Unknown sender."}, status=400)

    ref = payload.get("ref", "")
    if not ref.startswith("refs/heads/") or not sha or set(sha) == {"0"}:
        return Response({"ignored": "not a branch push"})
    branch = ref.removeprefix("refs/heads/")
    started = []
    for env in project.environments.filter(branch=branch, ci_mode=Environment.CIMode.ORBIT).select_related("server"):
        if env.server_id is None:
            continue
        deployment = create_deployment(env, trigger=Deployment.Trigger.PUSH, sha=sha, message=message.splitlines()[0] if message else "", author=author, branch=branch)
        started.append({"environment": env.slug, "deployment": deployment.number})
    return Response({"branch": branch, "deployments": started})


def _project_for_token(token):
    digest = hashlib.sha256((token or "").encode()).hexdigest()
    project = Project.objects.filter(deploy_hook_hash=digest).first()
    if project is None or not hmac.compare_digest(project.deploy_hook_hash, digest):
        return None
    return project


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([HookThrottle])
def deploy_hook(request, token):
    project = _project_for_token(token)
    if project is None:
        return Response({"detail": "Not found."}, status=404)
    slug = str(request.data.get("environment") or "")
    envs = project.environments.select_related("server")
    env = envs.filter(slug=slug).first() if slug else (envs.first() if envs.count() == 1 else None)
    if env is None:
        return Response({"detail": "Name the environment (its slug)."}, status=400)
    sha = str(request.data.get("sha") or "")[:40]
    deployment = create_deployment(
        env, trigger=Deployment.Trigger.HOOK, sha=sha, message=str(request.data.get("message") or "")[:300],
        author=str(request.data.get("author") or "")[:120], branch=str(request.data.get("branch") or "") or None,
    )
    return Response(
        {"id": deployment.pk, "number": deployment.number, "status": deployment.status, "url": f"{settings.PUBLIC_URL}/deployments/{deployment.pk}"},
        status=201,
    )


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([HookThrottle])
def deploy_hook_status(request, token, deployment_id):
    project = _project_for_token(token)
    if project is None:
        return Response({"detail": "Not found."}, status=404)
    deployment = Deployment.objects.filter(pk=deployment_id, environment__project=project).first()
    if deployment is None:
        return Response({"detail": "Not found."}, status=404)
    return Response({"status": deployment.status, "number": deployment.number, "error": deployment.error[:300]})
