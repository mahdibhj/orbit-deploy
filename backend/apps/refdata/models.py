"""Reference data: what an application needs to work and that no usage creates (a catalog, platform characters,
price lists, feature flags...), carried from where it is authored to every environment that runs the application.

The application defines what it is (for instance `manage.py export_reference_data` / `import_reference_data`); Orbit carries
it. A *release* is one bundle pushed from the authoring machine: a manifest (rows by natural key, file index) plus
content-addressed blobs in the project's object storage, so a push only uploads what changed and a server only downloads
what it lacks. A *sync* applies one release to one environment, over SSH, with the application's own import command:
the environment re-encrypts the files with its own keys and never receives usage data (accounts, orders...)."""

import hashlib
import secrets

from django.conf import settings
from django.db import models

from config.encryption import EncryptedTextField


class ReferenceConfig(models.Model):
    project = models.OneToOneField("projects.Project", on_delete=models.CASCADE, related_name="reference_config")
    # The push script (`deploy/push_reference.py`) authenticates with this. Looked up by hash, shown from the ciphertext.
    token = EncryptedTextField(blank=True)
    token_hash = models.CharField(max_length=64, blank=True, db_index=True)
    # Where bundles live. Empty = the first storage target of Orbit (the one backups use).
    storage = models.ForeignKey("backups.StorageTarget", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    def rotate_token(self):
        token = secrets.token_urlsafe(32)
        self.token = token
        self.token_hash = hashlib.sha256(token.encode()).hexdigest()
        return token


class ReferenceRelease(models.Model):
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="reference_releases")
    version = models.CharField(max_length=32)
    manifest_key = models.CharField(max_length=400)
    rows = models.PositiveIntegerField(default=0)
    files = models.PositiveIntegerField(default=0)
    size_bytes = models.BigIntegerField(default=0)
    note = models.CharField(max_length=300, blank=True)
    source = models.CharField(max_length=120, blank=True, help_text="Machine that pushed it.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["project", "version"], name="unique_reference_version")]

    def __str__(self):
        return f"{self.project.slug} reference {self.version}"


class EnvironmentReference(models.Model):
    environment = models.OneToOneField("projects.Environment", on_delete=models.CASCADE, related_name="reference")
    # On: every new release is applied as soon as it is pushed, and at each deployment if it is not there yet.
    auto = models.BooleanField(default=True)
    applied = models.ForeignKey(ReferenceRelease, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    applied_at = models.DateTimeField(null=True, blank=True)


class ReferenceSync(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued"
        RUNNING = "running"
        SUCCEEDED = "succeeded"
        FAILED = "failed"
        # The environment's database is older than the release: it is applied by the next deployment.
        WAITING = "waiting", "Waiting for a deployment"

    class Trigger(models.TextChoices):
        PUSH = "push", "Pushed from the authoring machine"
        DEPLOY = "deploy", "During a deployment"
        MANUAL = "manual", "By hand"

    environment = models.ForeignKey("projects.Environment", on_delete=models.CASCADE, related_name="reference_syncs")
    release = models.ForeignKey(ReferenceRelease, on_delete=models.CASCADE, related_name="syncs")
    trigger = models.CharField(max_length=8, choices=Trigger.choices, default=Trigger.MANUAL)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    result = models.JSONField(default=dict, blank=True)
    log = models.TextField(blank=True)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at", "-pk"]
