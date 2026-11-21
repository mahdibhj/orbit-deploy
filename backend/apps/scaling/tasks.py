import logging

from celery import shared_task

from .models import AutoscaleRule, ScalingEvent
from .services import apply, evaluate

logger = logging.getLogger("orbit.scaling")


@shared_task
def apply_scaling(event_id):
    event = ScalingEvent.objects.select_related("actor").filter(pk=event_id, status="pending").first()
    if event is not None:
        apply(event)


@shared_task
def evaluate_autoscaling():
    for rule in AutoscaleRule.objects.filter(enabled=True).select_related("environment__server", "environment__project"):
        try:
            evaluate(rule)
        except Exception:  # noqa: BLE001 - one bad rule must not stop the others
            logger.exception("Autoscale rule %s failed", rule.pk)
