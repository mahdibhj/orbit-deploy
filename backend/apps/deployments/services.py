from django.db import transaction
from django.db.models import Max

from apps.audit.journal import record
from apps.projects.models import Environment
from apps.realtime.broadcast import broadcast
from apps.servers.models import Server
from config.exceptions import OrbitError

from .models import Deployment, Step
from .runner import STEPS


def create_deployment(environment, *, trigger, actor=None, sha="", message="", author="", branch=None, rollback_of=None, promoted_from=None):
    if environment.server_id is None:
        raise OrbitError("Choose a server for this environment first.", code="no_server")
    with transaction.atomic():
        env = Environment.objects.select_for_update(of=("self",)).select_related("server", "current_deployment", "project").get(pk=environment.pk)
        number = (env.deployments.aggregate(n=Max("number"))["n"] or 0) + 1
        ready = env.server.status == Server.Status.READY
        deployment = Deployment.objects.create(
            environment=env,
            number=number,
            status=Deployment.Status.QUEUED if ready else Deployment.Status.WAITING,
            trigger=trigger,
            branch=branch or env.branch,
            commit_sha=sha[:40],
            commit_message=message[:300],
            commit_author=author[:120],
            previous_sha=env.current_deployment.commit_sha if env.current_deployment else "",
            rollback_of=rollback_of,
            promoted_from=promoted_from,
            created_by=actor if getattr(actor, "is_authenticated", False) else None,
        )
        Step.objects.bulk_create(Step(deployment=deployment, key=k, name=n, position=i) for i, (k, n) in enumerate(STEPS))
        if trigger in (Deployment.Trigger.PUSH, Deployment.Trigger.HOOK):
            # Three quick pushes: only the newest one is worth building.
            superseded = env.deployments.filter(status__in=[Deployment.Status.QUEUED, Deployment.Status.WAITING], trigger__in=[Deployment.Trigger.PUSH, Deployment.Trigger.HOOK]).exclude(pk=deployment.pk)
            superseded.update(status=Deployment.Status.CANCELLED, error=f"Superseded by #{number}.")
        if not ready and env.status in (Environment.Status.NEW,):
            Environment.objects.filter(pk=env.pk).update(status=Environment.Status.WAITING)

    who = actor.display_name if getattr(actor, "is_authenticated", False) else {"push": "A git push", "hook": "CI"}.get(trigger, "Orbit")
    record(
        "deployment.created", f"{who} started {env} #{number}" + ("" if ready else " (it starts once the server is ready)"),
        actor=actor, target=deployment, project_id=env.project_id, link=f"/deployments/{deployment.pk}",
    )
    broadcast("activity", {"type": "deployment", "id": deployment.pk, "status": deployment.status})
    if ready:
        _enqueue(deployment)
    else:
        # The server may have become ready between the check above and now: never leave a deployment waiting forever.
        server = Server.objects.get(pk=env.server_id)
        if server.status == Server.Status.READY:
            release_waiting(server)
    return deployment


def _enqueue(deployment):
    from .tasks import run_deployment

    transaction.on_commit(lambda: run_deployment.delay(deployment.pk))


def release_waiting(server):
    waiting = Deployment.objects.filter(environment__server=server, status=Deployment.Status.WAITING).order_by("created_at")
    for deployment in waiting:
        updated = Deployment.objects.filter(pk=deployment.pk, status=Deployment.Status.WAITING).update(status=Deployment.Status.QUEUED)
        if updated:
            _enqueue(deployment)
