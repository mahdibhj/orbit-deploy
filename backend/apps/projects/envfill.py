"""Turns an example env file into a working one, so a beginner never generates a key by hand.

Conventions understood (the REPLACE_… style below, and common ones):

    KEY=REPLACE_generate                 a secret Orbit generates (Django key, Fernet key, password, token)
    KEY=…REPLACE_same_as_OTHER…          the value of OTHER, inside a URL for instance
    KEY=REPLACE_you@example.com          your e-mail address
    KEY=REPLACE_YOUR_OFFICE_OR_VPN_IP/32 your current IP address
    www.example.com / example.com        the environment's domain
    KEY=REPLACE_anything-else            needs you: a third-party key Orbit cannot invent (with a hint where to find it)
    KEY=change-me / empty secret         generated, when the key name says it is a secret
"""

import re
import secrets
import string

from cryptography.fernet import Fernet

SECRET_NAME = re.compile(r"(SECRET|PASSWORD|PASSWD|TOKEN|PRIVATE|API_KEY|_KEY$|^KEY$|DSN|CREDENTIAL)", re.I)
URL_WITH_PASSWORD = re.compile(r"^[a-z][a-z0-9+.-]*://[^/\s:@]*:[^/\s@]+@", re.I)
SAME_AS = re.compile(r"REPLACE_same_as_([A-Z0-9_]+)")
# REPLACE_… (production example files) and replace-me / change-me (development ones: pk_test_replace-me…).
PLACEHOLDER = re.compile(r"REPLACE_[A-Za-z0-9_@.\-]*|(?i:replace[-_]?me|change[-_]?me)\b")
WEAK_VALUES = {"change-me", "changeme", "change_me", "secret", "password", "your-secret-key-here"}

HINTS = {
    "CLERK_PUBLISHABLE_KEY": "Clerk dashboard > API keys (pk_live_… for production).",
    "CLERK_SECRET_KEY": "Clerk dashboard > API keys (sk_live_… for production).",
    "STRIPE_SECRET_KEY": "Stripe dashboard > Developers > API keys (sk_live_…).",
    "STRIPE_WEBHOOK_SECRET": "Stripe dashboard > Developers > Webhooks > your endpoint > Signing secret (whsec_…).",
    "OPENAI_API_KEY": "platform.openai.com > API keys.",
    "GELATO_API_KEY": "Gelato dashboard > Developer > API keys.",
    "GELATO_WEBHOOK_SECRET": "Any long random string; register the same one with Gelato's webhook.",
    "TURNSTILE_SECRET_KEY": "Cloudflare dashboard > Turnstile > your site > Secret key.",
    "NEXT_PUBLIC_TURNSTILE_SITE_KEY": "Cloudflare dashboard > Turnstile > your site > Site key.",
    "AI_DAILY_CEILING_USD": "Your decision: the most AI providers may cost in 24 hours, in USD.",
    "SENTRY_DSN": "Sentry > Project settings > Client keys (DSN).",
}


def django_secret_key() -> str:
    # Django's alphabet without `$`, quotes and backslash, so the value is safe unquoted in .env and in shell scripts.
    alphabet = string.ascii_letters + string.digits + "!@%^&*(-_=+)"
    return "".join(secrets.choice(alphabet) for _ in range(64))


def generate_for(key: str) -> str:
    upper = key.upper()
    if "FERNET" in upper:
        return Fernet.generate_key().decode()
    if upper in ("API_SECRET_KEY", "SECRET_KEY", "DJANGO_SECRET_KEY") or upper.endswith("_SECRET_KEY") and "DJANGO" in upper:
        return django_secret_key()
    if "PASSWORD" in upper:
        return secrets.token_urlsafe(24)  # URL-safe: it is embedded in DATABASE_URL / redis:// URLs
    return secrets.token_urlsafe(32)


def parse(text: str) -> list[dict]:
    """Reads a .env the way Docker Compose does, forgiving what editors and copy-paste add: a BOM, Windows line ends,
    `export `, spaces around `=`, quotes (with a comment after them), `# comments` after a value, multi-line quoted
    values (PEM keys). The last occurrence of a key wins, as in Compose."""
    text = (text or "").lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    found: dict[str, dict] = {}
    comments: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip().lstrip("﻿")
        i += 1
        if not line:
            comments = []
            continue
        if line.startswith("#"):
            comments.append(line.lstrip("#").strip())
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if value[:1] in ("'", '"'):
            quote = value[0]
            body = value[1:]
            # A quoted value may span several lines (a PEM key): read until the closing quote.
            while quote not in body and i < len(lines):
                body += "\n" + lines[i]
                i += 1
            end = body.find(quote)
            value = body[:end] if end >= 0 else body
            if quote == '"':
                value = value.replace("\\n", "\n") if "BEGIN" in value else value
        else:
            # An unquoted value ends at " #": KEY=abc # comment -> abc. A # inside the value (abc#def) stays.
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            found.pop(key, None)
            found[key] = {"key": key, "value": value, "comment": " ".join(comments)[:400]}
        comments = []
    return list(found.values())


# Secrets that belong to the application itself, which Orbit may invent. A third-party key (OPENAI_API_KEY…) is never
# invented: a random value there would only fail later, far from here.
INTERNAL_SECRET = re.compile(
    r"(PASSWORD|FERNET|^API_SECRET_KEY$|^SECRET_KEY$|DJANGO_SECRET_KEY|JWT_SECRET|SESSION_SECRET|ENCRYPTION_KEY|SIGNING_KEY)", re.I
)


def wants_generation(key: str, value: str) -> bool:
    if value == "REPLACE_generate":
        return True
    if SAME_AS.search(value) or key in HINTS or URL_WITH_PASSWORD.match(value):
        return False
    return bool(INTERNAL_SECRET.search(key)) and (value == "" or value.lower() in WEAK_VALUES)


def is_secret(key: str, value: str) -> bool:
    if key.upper().startswith("NEXT_PUBLIC_") or key.upper().endswith("_PUBLISHABLE_KEY"):
        return False
    return bool(SECRET_NAME.search(key) or URL_WITH_PASSWORD.match(value or ""))


def root_domain(domain: str) -> str:
    return domain[4:] if domain.startswith("www.") else domain


def fill(text: str, *, domain: str = "", email: str = "", ip: str = "", existing: dict | None = None) -> list[dict]:
    """Returns one row per variable: {key, value, status, hint, is_secret}. Status is one of `generated`, `derived`,
    `kept`, `needs_input`, `existing` (already set in Orbit and kept) or `updated` (the file brings a real value that
    replaces Orbit's). A value already in Orbit is only kept when the file has nothing better for it: a placeholder,
    an empty value, a secret to generate or an example domain. A real key pasted in the file always wins."""
    existing = existing or {}
    entries = parse(text)
    values: dict[str, str] = {}
    rows: dict[str, dict] = {}
    root = root_domain(domain) if domain else ""

    def merge(row):
        key = row["key"]
        if key not in existing:
            return
        candidate = row["value"] or ""
        useless = (
            row["status"] == "generated" or not candidate.strip() or PLACEHOLDER.search(candidate) or SAME_AS.search(candidate)
            or "example.com" in candidate
        )
        if useless or candidate == existing[key]:
            row.update(value=existing[key], status="existing", hint="Already set in Orbit: kept as is.")
        else:
            row.update(status="updated", hint="Your file's value replaces the one Orbit had.")
            row["is_secret"] = row["is_secret"] or is_secret(key, candidate)
        values[key] = row["value"]

    for entry in entries:
        key, value = entry["key"], entry["value"]
        row = {"key": key, "value": value, "status": "kept", "hint": entry["comment"], "is_secret": is_secret(key, value)}
        if wants_generation(key, value):
            row.update(value=generate_for(key), status="generated", hint="Generated by Orbit (random, strong).")
        else:
            changed = value
            if root:
                changed = changed.replace("www.example.com", domain).replace("example.com", root)
                changed = changed.replace("REPLACE_YOUR_INTERNAL_DOMAIN", root)
            if email and re.fullmatch(r"REPLACE_[^@\s]*@[^@\s]+", changed):
                changed = email
            if ip:
                changed = changed.replace("REPLACE_YOUR_OFFICE_OR_VPN_IP", ip)
            if changed != value:
                hint = "Filled from your domain" if root and (domain in changed or root in changed) else "Filled from your account"
                if ip and ip in changed and ip not in value:
                    hint = f"Your current IP address ({ip}). Add others, comma-separated, if your team works from several places."
                row.update(value=changed, status="derived", hint=hint)
        rows[key] = row
        values[key] = row["value"]
        if not SAME_AS.search(row["value"]):
            merge(row)

    # Second pass: values that copy another one (REPLACE_same_as_X), once every X is known (kept values included).
    for key, row in rows.items():
        if SAME_AS.search(row["value"]):
            resolved = SAME_AS.sub(lambda m: values.get(m.group(1), m.group(0)), row["value"])
            row["value"] = resolved
            values[key] = resolved
            if not SAME_AS.search(resolved):
                row["status"] = "derived" if row["status"] == "kept" else row["status"]
                row["hint"] = "Built from the values above."
                row["is_secret"] = row["is_secret"] or is_secret(key, resolved)
            merge(row)

    for row in rows.values():
        if row["status"] not in ("existing", "updated") and PLACEHOLDER.search(row["value"]):
            row["status"] = "needs_input"
            row["hint"] = HINTS.get(row["key"], row["hint"] or "Orbit cannot guess this one: paste it from the service it belongs to.")
            row["value"] = "" if row["value"].startswith("REPLACE_") else row["value"]
    return list(rows.values())
