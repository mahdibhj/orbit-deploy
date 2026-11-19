"""What Orbit deploys.

A Project is one Git repository holding a Docker Compose application. An Environment is one running copy of it
(production, staging…) on one server, from one branch, at one domain, with its own variables. Variables are written
to `.env` on the server at each deployment (mode 600) and are ciphertext in Orbit's database."""

import secrets

from django.conf import settings
from django.db import models

from config.encryption import EncryptedTextField


class Project(models.Model):
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=40, unique=True)
    description = models.CharField(max_length=200, blank=True)
    template = models.CharField(max_length=32, default="django-next")
    color = models.CharField(max_length=16, default="violet")

    repo_url = models.CharField(max_length=300, blank=True)
    default_branch = models.CharField(max_length=100, default="main")
    compose_files = models.JSONField(default=list)

    # Read-only deploy key for private repositories over SSH (GitHub/GitLab "Deploy keys").
    deploy_key_public = models.TextField(blank=True)
    deploy_key_private = EncryptedTextField(blank=True)
    # GitHub/GitLab push webhooks are signed with this secret.
    webhook_secret = EncryptedTextField(blank=True)
    # The CI deploy hook (GitHub Actions calls it after the tests pass). Looked up by hash, shown from the ciphertext.
    deploy_hook_token = EncryptedTextField(blank=True)
    deploy_hook_hash = models.CharField(max_length=64, blank=True, db_index=True)

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def uses_ssh_git(self):
        return self.repo_url.startswith(("git@", "ssh://"))

    def rotate_hook_secrets(self):
        import hashlib

        self.webhook_secret = secrets.token_hex(24)
        token = secrets.token_urlsafe(32)
        self.deploy_hook_token = token
        self.deploy_hook_hash = hashlib.sha256(token.encode()).hexdigest()


class Environment(models.Model):
    class Kind(models.TextChoices):
        PRODUCTION = "production", "Production"
        STAGING = "staging", "Staging"
        PREVIEW = "preview", "Preview"

    class CIMode(models.TextChoices):
        ORBIT = "orbit", "Orbit deploys on every push"
        EXTERNAL = "external", "Deploy after CI passes (GitHub Actions)"
        MANUAL = "manual", "Only when I click Deploy"

    class Status(models.TextChoices):
        NEW = "new", "Never deployed"
        WAITING = "waiting", "Waiting for its server"
        DEPLOYING = "deploying", "Deploying"
        LIVE = "live", "Live"
        FAILED = "failed", "Last deployment failed"
        STOPPED = "stopped", "Stopped"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="environments")
    name = models.CharField(max_length=40)
    slug = models.SlugField(max_length=40)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.PRODUCTION)
    server = models.ForeignKey("servers.Server", on_delete=models.PROTECT, null=True, blank=True, related_name="environments")
    branch = models.CharField(max_length=100, default="main")
    domain = models.CharField(max_length=253, blank=True)
    ci_mode = models.CharField(max_length=16, choices=CIMode.choices, default=CIMode.ORBIT)
    health_path = models.CharField(max_length=200, default="/")
    pre_deploy_backup = models.BooleanField(default=True)
    test_command = models.CharField(max_length=500, blank=True)
    rollback_on_failure = models.BooleanField(default=True)
    compose_project_name = models.CharField(max_length=80, blank=True)  # discovered from `docker compose config`
    # [{name, image, replicas, scalable, stateful, reason}] discovered at each deployment; replicas are Orbit's to set.
    services = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NEW)
    current_deployment = models.ForeignKey("deployments.Deployment", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    dns_ok = models.BooleanField(null=True)
    dns_checked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["project", "created_at"]
        constraints = [models.UniqueConstraint(fields=["project", "slug"], name="unique_environment_slug")]

    def __str__(self):
        return f"{self.project.name} / {self.name}"

    @property
    def path(self):
        return f"{settings.ORBIT_SERVER_ROOT}/{self.project.slug}-{self.slug}"

    @property
    def url(self):
        return f"https://{self.domain}" if self.domain else ""

    def compose_command(self, with_orbit_overlay=True):
        files = list(self.project.compose_files or ["docker-compose.yml"])
        if with_orbit_overlay:
            files.append(".orbit/docker-compose.orbit.yml")
        return "docker compose " + " ".join(f"-f {f}" for f in files)

    def as_env_file(self):
        lines = ["# Written by Orbit at each deployment. Edit the variables in Orbit, not here."]
        for var in self.variables.order_by("key"):
            lines.append(f"{var.key}={dotenv_value(var.value or '')}")
        return "\n".join(lines) + "\n"


def dotenv_value(value: str) -> str:
    """Plain when it can be (scripts on the server `grep KEY= .env | cut -d= -f2`), quoted only when Compose would
    otherwise misread it: single quotes are literal (no `$` interpolation), double quotes when a single quote is inside."""
    if not any(c in value for c in " \t#\"'$\n\\`"):
        return value
    if "'" not in value and "\n" not in value:
        return f"'{value}'"
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("$", "$$")
    return f'"{escaped}"'


class Variable(models.Model):
    class Source(models.TextChoices):
        MANUAL = "manual", "Entered by hand"
        GENERATED = "generated", "Generated by Orbit"
        DERIVED = "derived", "Filled from your domain or account"
        IMPORTED = "imported", "Imported from the example file"

    environment = models.ForeignKey(Environment, on_delete=models.CASCADE, related_name="variables")
    key = models.CharField(max_length=120)
    value = EncryptedTextField(blank=True)
    is_secret = models.BooleanField(default=False)
    source = models.CharField(max_length=16, choices=Source.choices, default=Source.MANUAL)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key"]
        constraints = [models.UniqueConstraint(fields=["environment", "key"], name="unique_variable_key")]
