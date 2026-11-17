from django.conf import settings
from django.db import models

from config.encryption import EncryptedJSONField


class ProviderKind(models.TextChoices):
    HETZNER = "hetzner", "Hetzner Cloud"
    DIGITALOCEAN = "digitalocean", "DigitalOcean"
    AWS = "aws", "Amazon Web Services"
    OVH = "ovh", "OVHcloud"
    DEMO = "demo", "Demo (simulated)"


class CloudAccount(models.Model):
    """A connection to one cloud project/account. The API credentials are ciphertext at rest and never sent back."""

    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=16, choices=ProviderKind.choices)
    credentials = EncryptedJSONField(blank=True, default=dict)
    default_region = models.CharField(max_length=40, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    account_label = models.CharField(max_length=120, blank=True)  # what the provider says this token belongs to

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def driver(self):
        from .drivers import get_driver

        return get_driver(self.kind, self.credentials)
