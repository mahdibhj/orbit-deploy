from django.conf import settings
from django.db import models


class Deployment(models.Model):
    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for the server"
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Live"
        FAILED = "failed", "Failed"
        ROLLED_BACK = "rolled_back", "Failed, rolled back"
        CANCELLED = "cancelled", "Cancelled"

    class Trigger(models.TextChoices):
        MANUAL = "manual", "Deployed by hand"
        PUSH = "push", "Git push"
        HOOK = "hook", "CI deploy hook"
        ROLLBACK = "rollback", "Rollback"
        REDEPLOY = "redeploy", "Redeploy"
        CONFIG = "config", "Configuration change"
        PROMOTE = "promote", "Promotion"

    ACTIVE = (Status.WAITING, Status.QUEUED, Status.RUNNING)
    FINISHED = (Status.SUCCEEDED, Status.FAILED, Status.ROLLED_BACK, Status.CANCELLED)

    environment = models.ForeignKey("projects.Environment", on_delete=models.CASCADE, related_name="deployments")
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    trigger = models.CharField(max_length=16, choices=Trigger.choices, default=Trigger.MANUAL)
    branch = models.CharField(max_length=100, blank=True)
    commit_sha = models.CharField(max_length=40, blank=True)
    commit_message = models.CharField(max_length=300, blank=True)
    commit_author = models.CharField(max_length=120, blank=True)
    previous_sha = models.CharField(max_length=40, blank=True)  # what was live before: the rollback target
    rollback_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # A promotion: the deployment of another environment (staging) whose exact commit this one puts live.
    promoted_from = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="promotions")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)
    cancel_requested = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["environment", "number"], name="unique_deployment_number")]

    @property
    def duration(self):
        if self.started_at and self.finished_at:
            return (self.finished_at - self.started_at).total_seconds()
        return None


class Step(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        RUNNING = "running"
        SUCCEEDED = "succeeded"
        FAILED = "failed"
        SKIPPED = "skipped"

    deployment = models.ForeignKey(Deployment, on_delete=models.CASCADE, related_name="steps")
    key = models.CharField(max_length=24)
    name = models.CharField(max_length=80)
    position = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["position"]


class LogLine(models.Model):
    deployment = models.ForeignKey(Deployment, on_delete=models.CASCADE, related_name="lines")
    seq = models.PositiveIntegerField()
    step = models.CharField(max_length=24, blank=True)
    text = models.TextField()
    level = models.CharField(max_length=8, default="out")  # out | info | error | success
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["seq"]
        indexes = [models.Index(fields=["deployment", "seq"])]
