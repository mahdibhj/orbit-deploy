import logging

from celery import shared_task
from django.core.cache import cache

from .models import Deployment

logger = logging.getLogger("orbit.deployments")
LOCK_TTL = 3 * 3600


@shared_task(bind=True, max_retries=None)
def run_deployment(self, deployment_id):
    deployment = Deployment.objects.filter(pk=deployment_id).only("status", "environment_id").first()
    if deployment is None or deployment.status != Deployment.Status.QUEUED:
        return
    # One deployment at a time per environment, whatever the number of workers: the next one waits its turn.
    lock = f"deploy-lock:{deployment.environment_id}"
    if not cache.add(lock, deployment_id, LOCK_TTL):
        raise self.retry(countdown=10)
    try:
        from .runner import run

        run(deployment_id)
    except Exception as exc:  # noqa: BLE001 - a bug must still end the deployment, not leave it "running" forever
        logger.exception("Deployment %s crashed", deployment_id)
        from django.utils import timezone

        from apps.projects.models import Environment

        Deployment.objects.filter(pk=deployment_id, status=Deployment.Status.RUNNING).update(
            status=Deployment.Status.FAILED, finished_at=timezone.now(), error=f"Orbit hit an internal error: {exc}"
        )
        Environment.objects.filter(pk=deployment.environment_id, status=Environment.Status.DEPLOYING).update(status=Environment.Status.FAILED)
    finally:
        if cache.get(lock) == deployment_id:
            cache.delete(lock)
