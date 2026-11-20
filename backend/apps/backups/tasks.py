from celery import shared_task
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User
from apps.projects.models import Environment

from . import services
from .models import BackupPolicy, Restore


@shared_task
def run_backup(environment_id, trigger="manual", actor_id=None):
    env = Environment.objects.select_related("project", "server").filter(pk=environment_id).first()
    if env is None or env.server is None:
        return
    services.backup_now(env, trigger=trigger, actor=User.objects.filter(pk=actor_id).first() if actor_id else None)


@shared_task
def run_restore(restore_id):
    restore = Restore.objects.select_related("backup__environment__project", "backup__environment__server").filter(pk=restore_id).first()
    if restore is not None:
        services.restore(restore)


@shared_task
def schedule_due_backups():
    now = timezone.now()
    due = BackupPolicy.objects.filter(enabled=True).filter(Q(next_run_at__lte=now) | Q(next_run_at__isnull=True))
    for policy in due.select_related("environment__server"):
        BackupPolicy.objects.filter(pk=policy.pk).update(next_run_at=services.next_run(policy.schedule, now))
        server = policy.environment.server
        # Only environments that run somewhere: a backup of something never deployed has nothing to save.
        if server is not None and server.status == "ready" and policy.environment.current_deployment_id:
            run_backup.delay(policy.environment_id, "scheduled")
