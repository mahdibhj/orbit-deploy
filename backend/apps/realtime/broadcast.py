"""Fire-and-forget pushes to the live views. A dead Redis never fails the work being reported: the pages fall back to
polling, and everything pushed here is also in the database."""

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

logger = logging.getLogger("orbit.realtime")


def broadcast(group: str, payload: dict):
    try:
        layer = get_channel_layer()
        if layer is None:
            return
        async_to_sync(layer.group_send)(group, {"type": "push", "payload": payload})
    except Exception:  # noqa: BLE001
        logger.debug("broadcast to %s failed", group, exc_info=True)
