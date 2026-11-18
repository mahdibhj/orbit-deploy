from django.conf import settings
from django.db import models

from config.encryption import EncryptedTextField

DEFAULT_FIREWALL = [
    {"port": "22", "protocol": "tcp", "source": "any", "label": "SSH (Orbit manages the server through it)"},
    {"port": "80", "protocol": "tcp", "source": "any", "label": "HTTP (redirects to HTTPS, Let's Encrypt)"},
    {"port": "443", "protocol": "tcp", "source": "any", "label": "HTTPS"},
]


class SSHKey(models.Model):
    """The installation's own key pair. Orbit generates it once; the public half goes to each cloud (and into the
    `authorized_keys` of your own servers), the private half never leaves Orbit's database, encrypted."""

    name = models.CharField(max_length=80, default="orbit")
    public_key = models.TextField()
    private_key = EncryptedTextField()
    fingerprint = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)


class Server(models.Model):
    class Status(models.TextChoices):
        PROVISIONING = "provisioning", "Creating the machine"
        BOOTSTRAPPING = "bootstrapping", "Installing Docker"
        READY = "ready", "Ready"
        RESIZING = "resizing", "Resizing"
        REBOOTING = "rebooting", "Rebooting"
        UNREACHABLE = "unreachable", "Unreachable"
        ERROR = "error", "Error"
        DELETING = "deleting", "Deleting"
        DELETED = "deleted", "Deleted"

    class Provider(models.TextChoices):
        HETZNER = "hetzner", "Hetzner Cloud"
        DIGITALOCEAN = "digitalocean", "DigitalOcean"
        AWS = "aws", "AWS EC2"
        OVH = "ovh", "OVHcloud Public Cloud"
        DEMO = "demo", "Demo"
        CUSTOM = "custom", "Your own server"

    name = models.CharField(max_length=63)
    provider = models.CharField(max_length=16, choices=Provider.choices)
    account = models.ForeignKey("providers.CloudAccount", on_delete=models.PROTECT, null=True, blank=True, related_name="servers")
    provider_id = models.CharField(max_length=64, blank=True)
    provider_meta = models.JSONField(default=dict, blank=True)
    region = models.CharField(max_length=40, blank=True)
    size = models.CharField(max_length=40, blank=True)
    vcpus = models.PositiveIntegerField(default=0)
    memory_gb = models.FloatField(default=0)
    disk_gb = models.PositiveIntegerField(default=0)
    price_monthly = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    ipv4 = models.GenericIPAddressField(protocol="IPv4", null=True, blank=True)
    ipv6 = models.CharField(max_length=64, blank=True)
    ssh_user = models.CharField(max_length=32, default="root")
    ssh_port = models.PositiveIntegerField(default=22)
    # Trust on first use: the host key seen at the first connection is pinned; a different one later is refused.
    host_key = models.TextField(blank=True)

    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROVISIONING)
    status_message = models.CharField(max_length=200, blank=True)
    error = models.TextField(blank=True)
    log = models.TextField(blank=True)  # provisioning / bootstrap / resize transcript, shown on the server page

    os_name = models.CharField(max_length=80, blank=True)
    docker_version = models.CharField(max_length=40, blank=True)
    firewall = models.JSONField(default=list, blank=True)

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    failed_checks = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def simulated(self):
        return self.provider == self.Provider.DEMO

    @property
    def managed(self):
        """Created through a cloud API (it can be resized, rebooted and deleted from here)."""
        return self.account_id is not None


class ServerMetric(models.Model):
    server = models.ForeignKey(Server, on_delete=models.CASCADE, related_name="metrics")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    cpu_percent = models.FloatField()
    memory_percent = models.FloatField()
    memory_used = models.BigIntegerField(default=0)
    memory_total = models.BigIntegerField(default=0)
    disk_percent = models.FloatField()
    disk_used = models.BigIntegerField(default=0)
    disk_total = models.BigIntegerField(default=0)
    load1 = models.FloatField(default=0)
    containers = models.JSONField(default=list)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["server", "-created_at"])]
