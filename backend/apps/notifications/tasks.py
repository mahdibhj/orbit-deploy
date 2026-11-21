from celery import shared_task

from .models import Channel
from .services import send


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def deliver(self, channel_id, verb, level, message, link=""):
    channel = Channel.objects.filter(pk=channel_id, enabled=True).first()
    if channel is None:
        return
    try:
        send(channel, verb, level, message, link)
        if channel.last_error:
            Channel.objects.filter(pk=channel.pk).update(last_error="")
    except Exception as exc:  # noqa: BLE001
        Channel.objects.filter(pk=channel.pk).update(last_error=str(exc)[:300])
        if self.request.called_directly or getattr(self.request, "is_eager", False):
            return
        raise self.retry(exc=exc) from exc
