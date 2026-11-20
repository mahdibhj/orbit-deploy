"""Backups of what cannot be rebuilt: the database and the data volumes of each environment.

Archives are written on the server first (`/var/backups/orbit/<project>-<env>/`), verified (gzip integrity, size,
SHA-256), then copied off the machine to S3-compatible storage. A backup on the same disk as the data dies with it:
the dashboard says so until an off-site target is set. Secrets (FERNET_KEY…) are never in the archives; they stay in
Orbit, encrypted, and you keep an offline copy."""

from django.conf import settings
from django.db import models

from config.encryption import EncryptedTextField

PROVIDER_ENDPOINTS = {
    "ovh": ("OVHcloud Object Storage", "https://s3.{region}.io.cloud.ovh.net"),
    "aws": ("Amazon S3", ""),
    "do_spaces": ("DigitalOcean Spaces", "https://{region}.digitaloceanspaces.com"),
    "r2": ("Cloudflare R2", "https://<account-id>.r2.cloudflarestorage.com"),
    "backblaze": ("Backblaze B2", "https://s3.{region}.backblazeb2.com"),
    "minio": ("MinIO / other S3", ""),
}


class StorageTarget(models.Model):
    name = models.CharField(max_length=80)
    provider = models.CharField(max_length=16, choices=[(k, v[0]) for k, v in PROVIDER_ENDPOINTS.items()], default="aws")
    endpoint_url = models.URLField(blank=True)
    region = models.CharField(max_length=40, blank=True)
    bucket = models.CharField(max_length=63)
    prefix = models.CharField(max_length=120, blank=True, default="orbit")
    access_key = EncryptedTextField()
    secret_key = EncryptedTextField()
    created_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def key_for(self, environment, filename):
        base = self.prefix.strip("/")
        folder = f"{environment.project.slug}-{environment.slug}"
        return f"{base}/{folder}/{filename}" if base else f"{folder}/{filename}"


class BackupPolicy(models.Model):
    environment = models.OneToOneField("projects.Environment", on_delete=models.CASCADE, related_name="backup_policy")
    enabled = models.BooleanField(default=True)
    schedule = models.CharField(max_length=60, default="15 3 * * *")  # cron, UTC
    retention_days = models.PositiveIntegerField(default=14)
    keep_local = models.PositiveIntegerField(default=3)
    target = models.ForeignKey(StorageTarget, on_delete=models.SET_NULL, null=True, blank=True, related_name="policies")
    include_database = models.BooleanField(default=True)
    db_service = models.CharField(max_length=60, blank=True)
    db_user_var = models.CharField(max_length=60, blank=True)
    db_name_var = models.CharField(max_length=60, blank=True)
    volume_paths = models.JSONField(default=list, blank=True)
    next_run_at = models.DateTimeField(null=True, blank=True)
    last_run_at = models.DateTimeField(null=True, blank=True)

    def has_anything(self):
        return bool((self.include_database and self.db_service) or self.volume_paths)


class Backup(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running"
        SUCCEEDED = "succeeded"
        FAILED = "failed"

    class Trigger(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        MANUAL = "manual", "By hand"
        PRE_DEPLOY = "pre-deploy", "Before a deployment"
        PRE_RESTORE = "pre-restore", "Before a restore"

    environment = models.ForeignKey("projects.Environment", on_delete=models.CASCADE, related_name="backups")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    trigger = models.CharField(max_length=12, choices=Trigger.choices, default=Trigger.MANUAL)
    started_at = models.DateTimeField(auto_now_add=True, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    size_bytes = models.BigIntegerField(default=0)
    # [{kind: "database"|"volumes", name, size, sha256, remote_key, local: bool}]
    files = models.JSONField(default=list)
    offsite = models.BooleanField(default=False)
    error = models.TextField(blank=True)
    log = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-started_at"]


class Restore(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running"
        SUCCEEDED = "succeeded"
        FAILED = "failed"

    backup = models.ForeignKey(Backup, on_delete=models.CASCADE, related_name="restores")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    restore_database = models.BooleanField(default=True)
    restore_volumes = models.BooleanField(default=True)
    safety_backup = models.ForeignKey(Backup, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    log = models.TextField(blank=True)
    error = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")

    class Meta:
        ordering = ["-started_at"]
