import base64
import hashlib

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.db import transaction


def generate_keypair(comment: str) -> tuple[str, str, str]:
    """An Ed25519 pair: (OpenSSH private key, `ssh-ed25519 AAAA… comment`, SHA256 fingerprint)."""
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption()
    ).decode()
    public_raw = key.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()
    blob = base64.b64decode(public_raw.split()[1])
    fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
    return private, f"{public_raw} {comment}", fingerprint


@transaction.atomic
def installation_key():
    from .models import SSHKey

    key = SSHKey.objects.select_for_update().order_by("pk").first()
    if key is None:
        private, public, fingerprint = generate_keypair("orbit@control-plane")
        key = SSHKey.objects.create(name="orbit", private_key=private, public_key=public, fingerprint=fingerprint)
    return key
