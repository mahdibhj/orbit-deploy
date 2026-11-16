from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .models import Session


@shared_task
def purge_expired_sessions():
    cutoff = timezone.now() - timedelta(days=30)
    Session.objects.filter(expires_at__lt=timezone.now()).update(revoked_at=timezone.now())
    deleted, _ = Session.objects.filter(revoked_at__lt=cutoff).delete()
    return deleted
