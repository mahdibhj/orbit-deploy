from celery import shared_task
from django.core.cache import cache

from .models import ReferenceSync

# The deployments' lock: a sync never runs while a deployment of the same environment does (and the other way round).
LOCK_TTL = 3 * 3600


@shared_task(bind=True, max_retries=None)
def run_sync(self, sync_id):
    sync = ReferenceSync.objects.select_related("environment__project", "environment__server", "release").filter(pk=sync_id).first()
    if sync is None or sync.status != ReferenceSync.Status.QUEUED or sync.environment.server is None:
        return
    lock = f"deploy-lock:{sync.environment_id}"
    owner = f"refsync-{sync_id}"
    if not cache.add(lock, owner, LOCK_TTL):
        raise self.retry(countdown=15)
    try:
        from .services import run_sync as run

        run(sync)
    finally:
        if cache.get(lock) == owner:
            cache.delete(lock)
