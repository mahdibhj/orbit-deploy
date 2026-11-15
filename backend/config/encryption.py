"""The single encryption mechanism for every stored secret: provider tokens, SSH private keys, environment variables,
storage credentials, webhook secrets. Declare a field with it and the value is ciphertext in the database and
plaintext in Python. Losing FERNET_KEY makes all of them unreadable: it is backed up offline, never next to the data.
"""

import json

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import models


def _fernet():
    return Fernet(settings.FERNET_KEY)


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


class EncryptedTextField(models.TextField):
    def get_prep_value(self, value):
        if not value:
            return value
        return encrypt(value)

    def from_db_value(self, value, expression, connection):
        if not value:
            return value
        try:
            return decrypt(value)
        except InvalidToken:
            # Written under another key: returned as-is rather than raising, so one bad row cannot take every read down.
            return value


class EncryptedJSONField(EncryptedTextField):
    """A dict stored as encrypted JSON (a provider's credentials: several values that only make sense together)."""

    def get_prep_value(self, value):
        if value in (None, "", {}):
            return ""
        return super().get_prep_value(json.dumps(value))

    def from_db_value(self, value, expression, connection):
        raw = super().from_db_value(value, expression, connection)
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return {}

    def to_python(self, value):
        if isinstance(value, dict):
            return value
        if not value:
            return {}
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return {}
