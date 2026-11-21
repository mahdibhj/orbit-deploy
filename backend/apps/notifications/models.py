from django.db import models

from config.encryption import EncryptedTextField

# The journal verbs worth interrupting someone for. A channel subscribes to a subset.
NOTIFIABLE_EVENTS = {
    "deployment.succeeded": "A deployment went live",
    "deployment.failed": "A deployment failed",
    "deployment.rolled_back": "A deployment was rolled back",
    "backup.failed": "A backup failed",
    "backup.succeeded": "A backup finished",
    "server.ready": "A server is ready",
    "server.error": "A server has a problem",
    "server.unreachable": "A server stopped answering",
    "scaling.changed": "A service was scaled",
}


class Channel(models.Model):
    class Kind(models.TextChoices):
        SLACK = "slack", "Slack"
        DISCORD = "discord", "Discord"
        WEBHOOK = "webhook", "Webhook (JSON)"

    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    url = EncryptedTextField()  # a Slack/Discord webhook URL is a credential: anyone holding it can post
    events = models.JSONField(default=list)
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name"]
