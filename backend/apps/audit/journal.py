import logging

from .models import Event

logger = logging.getLogger("orbit.audit")


def record(verb, message, *, actor=None, target=None, project_id=None, level=Event.Level.INFO, **metadata):
    """Writes one journal line and pushes it to the live activity feed. Never raises: an audit failure must not undo
    the action it describes (the action already happened)."""
    try:
        if actor is not None and not getattr(actor, "is_authenticated", False):
            actor = None
        target_type = target._meta.model_name if target is not None else ""
        target_id = str(target.pk) if target is not None else ""
        event = Event.objects.create(
            actor=actor,
            verb=verb,
            level=level,
            message=message[:300],
            target_type=target_type,
            target_id=target_id,
            project_id=project_id,
            metadata=metadata,
        )
    except Exception:  # noqa: BLE001
        logger.exception("Could not record audit event %s", verb)
        return None

    from apps.realtime.broadcast import broadcast

    broadcast("activity", {"type": "event", "event": serialize(event)})
    try:
        from apps.notifications.services import notify

        notify(event)
    except Exception:  # noqa: BLE001
        logger.exception("Notification failed for %s", verb)
    return event


def serialize(event):
    return {
        "id": event.id,
        "verb": event.verb,
        "level": event.level,
        "message": event.message,
        "target_type": event.target_type,
        "target_id": event.target_id,
        "project_id": event.project_id,
        "metadata": event.metadata,
        "actor": event.actor.display_name if event.actor_id else None,
        "created_at": event.created_at.isoformat(),
    }
