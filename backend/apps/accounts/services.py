import hashlib
import io

import pyotp
import segno
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Invite, Session, User, new_token


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        # The proxy appends the address it saw: the last entry is the one a client cannot forge.
        return forwarded.split(",")[-1].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def open_session(user: User, request=None) -> str:
    raw = new_token()
    now = timezone.now()
    Session.objects.create(
        user=user,
        token_hash=hash_token(raw),
        expires_at=now + settings.ORBIT_SESSION_ABSOLUTE,
        ip=client_ip(request) if request else None,
        user_agent=(request.META.get("HTTP_USER_AGENT", "")[:300] if request else ""),
    )
    User.objects.filter(pk=user.pk).update(last_seen_at=now)
    return raw


def resolve_session(raw: str):
    if not raw:
        return None
    session = Session.objects.select_related("user").filter(token_hash=hash_token(raw), revoked_at__isnull=True).first()
    if session is None:
        return None
    now = timezone.now()
    if session.expires_at <= now or session.last_used_at + settings.ORBIT_SESSION_IDLE <= now or not session.user.is_active:
        return None
    # Written at most once a minute: every API call goes through here.
    if (now - session.last_used_at).total_seconds() > 60:
        Session.objects.filter(pk=session.pk).update(last_used_at=now)
        User.objects.filter(pk=session.user_id).update(last_seen_at=now)
    return session


def revoke_session(session: Session):
    Session.objects.filter(pk=session.pk).update(revoked_at=timezone.now())


def revoke_all_sessions(user: User):
    Session.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=timezone.now())


# --- Second factor -----------------------------------------------------------------------------------------------------

def start_totp_enrolment(user: User) -> dict:
    secret = pyotp.random_base32()
    user.totp_secret = secret
    user.totp_enabled = False
    user.save(update_fields=["totp_secret", "totp_enabled"])
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="Orbit")
    buffer = io.BytesIO()
    segno.make(uri, error="m").save(buffer, kind="svg", scale=5, border=2, dark="#0b0b10", light="#ffffff")
    return {"secret": secret, "uri": uri, "qr_svg": buffer.getvalue().decode()}


def verify_totp(user: User, code: str) -> bool:
    if not user.totp_secret or not code:
        return False
    return pyotp.TOTP(user.totp_secret).verify(code.replace(" ", ""), valid_window=1)


# --- Invitations -------------------------------------------------------------------------------------------------------

def create_invite(email: str, role: str, created_by: User) -> tuple[Invite, str]:
    raw = new_token()
    invite = Invite.objects.create(
        email=email.lower(),
        role=role,
        token_hash=hash_token(raw),
        created_by=created_by,
        expires_at=timezone.now() + settings.ORBIT_INVITE_TTL,
    )
    return invite, raw


def find_invite(raw: str):
    invite = Invite.objects.filter(token_hash=hash_token(raw or ""), accepted_at__isnull=True).first()
    if invite is None or invite.expires_at <= timezone.now():
        return None
    return invite


@transaction.atomic
def accept_invite(invite: Invite, name: str, password: str) -> User:
    user = User.objects.filter(email=invite.email).first()
    if user is None:
        user = User.objects.create_user(email=invite.email, password=password, name=name, role=invite.role)
    else:
        user.name = name or user.name
        user.role = invite.role
        user.is_active = True
        user.set_password(password)
        user.save()
    invite.accepted_at = timezone.now()
    invite.save(update_fields=["accepted_at"])
    return user
