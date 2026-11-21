import httpx
from django.conf import settings

from .models import NOTIFIABLE_EVENTS, Channel

LEVEL_COLOURS = {"success": 0x22C55E, "error": 0xEF4444, "warning": 0xF59E0B, "info": 0x6366F1}


def notify(event):
    if event.verb not in NOTIFIABLE_EVENTS:
        return
    channels = [c for c in Channel.objects.filter(enabled=True) if event.verb in (c.events or [])]
    if not channels:
        return
    from .tasks import deliver

    for channel in channels:
        deliver.delay(channel.id, event.verb, event.level, event.message, event.metadata.get("link", ""))


def payload_for(channel, verb, level, message, link):
    url = f"{settings.PUBLIC_URL}{link}" if link else settings.PUBLIC_URL
    if channel.kind == Channel.Kind.SLACK:
        icon = {"success": ":white_check_mark:", "error": ":x:", "warning": ":warning:"}.get(level, ":information_source:")
        return {"text": f"{icon} {message} — <{url}|open in Orbit>"}
    if channel.kind == Channel.Kind.DISCORD:
        return {"embeds": [{"title": message, "url": url, "color": LEVEL_COLOURS.get(level, 0x6366F1), "footer": {"text": f"Orbit · {verb}"}}]}
    return {"event": verb, "level": level, "message": message, "url": url}


def send(channel, verb, level, message, link=""):
    response = httpx.post(channel.url, json=payload_for(channel, verb, level, message, link), timeout=10)
    response.raise_for_status()
