"""Two ways to grow, and Orbit tells you which one helps.

Horizontal: more copies of a stateless service (backend, celery, frontend) on the same server. It helps when each copy
is busy and the machine still has spare CPU. Vertical: a bigger machine (Servers > Resize), which is what helps when
the machine itself is saturated, and the only way to grow a database. Autoscaling rules move replicas between a
minimum and a maximum; when the machine is the bottleneck they recommend a resize instead of adding useless copies."""

from django.conf import settings
from django.db import models


class AutoscaleRule(models.Model):
    class Metric(models.TextChoices):
        CPU = "cpu", "CPU per copy"
        MEMORY = "memory", "Memory per copy"

    environment = models.ForeignKey("projects.Environment", on_delete=models.CASCADE, related_name="autoscale_rules")
    service = models.CharField(max_length=60)
    metric = models.CharField(max_length=10, choices=Metric.choices, default=Metric.CPU)
    scale_up_above = models.PositiveSmallIntegerField(default=70)
    scale_down_below = models.PositiveSmallIntegerField(default=20)
    min_replicas = models.PositiveSmallIntegerField(default=1)
    max_replicas = models.PositiveSmallIntegerField(default=4)
    sustained_minutes = models.PositiveSmallIntegerField(default=3)
    cooldown_minutes = models.PositiveSmallIntegerField(default=5)
    enabled = models.BooleanField(default=True)
    last_action_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["environment", "service"], name="one_rule_per_service")]


class ScalingEvent(models.Model):
    class Kind(models.TextChoices):
        REPLICAS = "replicas", "Replicas changed"
        RECOMMENDATION = "recommendation", "Recommendation"

    environment = models.ForeignKey("projects.Environment", on_delete=models.CASCADE, related_name="scaling_events")
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.REPLICAS)
    service = models.CharField(max_length=60, blank=True)
    from_replicas = models.PositiveSmallIntegerField(default=0)
    to_replicas = models.PositiveSmallIntegerField(default=0)
    reason = models.CharField(max_length=300)
    automatic = models.BooleanField(default=False)
    status = models.CharField(max_length=12, default="done")  # pending | done | failed
    error = models.TextField(blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
