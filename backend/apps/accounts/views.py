from django.contrib.auth import authenticate
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.audit.journal import record
from config.exceptions import OrbitError

from . import services
from .models import Invite, Role, Session, User
from .permissions import require_role
from .serializers import (
    AcceptInviteSerializer,
    CodeSerializer,
    InviteCreateSerializer,
    InviteSerializer,
    LoginSerializer,
    ProfileSerializer,
    SessionSerializer,
    SetupSerializer,
    UserSerializer,
)


class LoginThrottle(ScopedRateThrottle):
    scope = "login"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


def _signed_in(user, request, status_code=status.HTTP_200_OK):
    token = services.open_session(user, request)
    return Response({"token": token, "user": UserSerializer(user).data}, status=status_code)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def auth_status(request):
    """Whether this installation still needs its first account (the setup screen) — nothing else is public."""
    return Response({"needs_setup": not User.objects.exists()})


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle])
def setup(request):
    serializer = SetupSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        # Checked inside the transaction: two browsers racing the setup screen get one owner.
        if User.objects.select_for_update().exists():
            raise OrbitError("This installation already has an owner. Sign in instead.", code="already_setup", status_code=409)
        data = serializer.validated_data
        user = User.objects.create_user(
            email=data["email"], password=data["password"], name=data["name"], role=Role.OWNER, is_staff=True, is_superuser=True
        )
    record("account.setup", f"{user.display_name} created this Orbit installation", actor=user, target=user, level="success")
    return _signed_in(user, request, status.HTTP_201_CREATED)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle])
def login(request):
    serializer = LoginSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    user = authenticate(request, email=data["email"].lower(), password=data["password"])
    if user is None or not user.is_active:
        raise OrbitError("That e-mail and password do not match an account.", code="bad_credentials", status_code=401)
    if user.totp_enabled:
        if not data.get("code"):
            raise OrbitError("Enter the 6-digit code from your authenticator app.", code="mfa_required", status_code=401)
        if not services.verify_totp(user, data["code"]):
            raise OrbitError("That code is not valid. Codes change every 30 seconds.", code="mfa_invalid", status_code=401)
    record("account.login", f"{user.display_name} signed in", actor=user, target=user)
    return _signed_in(user, request)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout(request):
    if isinstance(request.auth, Session):
        services.revoke_session(request.auth)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def me(request):
    user = request.user
    if request.method == "PATCH":
        serializer = ProfileSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "name" in data:
            user.name = data["name"]
        if data.get("new_password"):
            user.set_password(data["new_password"])
            # Every other browser signs in again with the new password.
            Session.objects.filter(user=user, revoked_at__isnull=True).exclude(pk=request.auth.pk).update(revoked_at=timezone.now())
            record("account.password_changed", f"{user.display_name} changed their password", actor=user, target=user)
        user.save()
    return Response(UserSerializer(user).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def mfa_enroll(request):
    if request.user.totp_enabled:
        raise OrbitError("Two-factor authentication is already on. Turn it off first to change device.", code="mfa_on")
    return Response(services.start_totp_enrolment(request.user))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def mfa_confirm(request):
    serializer = CodeSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = request.user
    if not services.verify_totp(user, serializer.validated_data["code"]):
        raise OrbitError("That code is not valid. Check your phone's clock and try the next one.", code="mfa_invalid")
    user.totp_enabled = True
    user.save(update_fields=["totp_enabled"])
    record("account.mfa_enabled", f"{user.display_name} turned on two-factor authentication", actor=user, target=user, level="success")
    return Response(UserSerializer(user).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def mfa_disable(request):
    serializer = CodeSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = request.user
    if not services.verify_totp(user, serializer.validated_data["code"]):
        raise OrbitError("That code is not valid.", code="mfa_invalid")
    user.totp_enabled = False
    user.totp_secret = ""
    user.save(update_fields=["totp_enabled", "totp_secret"])
    record("account.mfa_disabled", f"{user.display_name} turned off two-factor authentication", actor=user, target=user, level="warning")
    return Response(UserSerializer(user).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_sessions(request):
    sessions = Session.objects.filter(user=request.user, revoked_at__isnull=True).order_by("-last_used_at")[:20]
    return Response(SessionSerializer(sessions, many=True, context={"request": request}).data)


# --- Team --------------------------------------------------------------------------------------------------------------

@api_view(["GET"])
def members(request):
    return Response(UserSerializer(User.objects.all(), many=True).data)


@api_view(["PATCH", "DELETE"])
@permission_classes([require_role(Role.OWNER)])
def member_detail(request, pk):
    member = User.objects.filter(pk=pk).first()
    if member is None:
        raise OrbitError("No such member.", code="not_found", status_code=404)
    if member.pk == request.user.pk:
        raise OrbitError("You cannot change your own role or remove yourself.", code="self")
    if request.method == "DELETE":
        member.is_active = False
        member.save(update_fields=["is_active"])
        services.revoke_all_sessions(member)
        record("team.member_removed", f"{request.user.display_name} removed {member.display_name}", actor=request.user, target=member, level="warning")
        return Response(status=status.HTTP_204_NO_CONTENT)
    role = request.data.get("role")
    if role not in Role.values:
        raise OrbitError("Unknown role.", code="invalid")
    member.role = role
    member.save(update_fields=["role"])
    record("team.role_changed", f"{member.display_name} is now {role}", actor=request.user, target=member)
    return Response(UserSerializer(member).data)


@api_view(["GET", "POST"])
@permission_classes([require_role(Role.ADMIN)])
def invites(request):
    if request.method == "GET":
        pending = Invite.objects.filter(accepted_at__isnull=True)
        return Response(InviteSerializer(pending, many=True).data)
    serializer = InviteCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    invite, raw = services.create_invite(created_by=request.user, **serializer.validated_data)
    record("team.invited", f"{request.user.display_name} invited {invite.email} as {invite.role}", actor=request.user, target=invite)
    return Response({**InviteSerializer(invite).data, "token": raw}, status=status.HTTP_201_CREATED)


@api_view(["DELETE"])
@permission_classes([require_role(Role.ADMIN)])
def invite_detail(request, pk):
    Invite.objects.filter(pk=pk, accepted_at__isnull=True).delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle])
def accept_invite(request):
    if request.method == "GET":
        invite = services.find_invite(request.query_params.get("token", ""))
        if invite is None:
            raise OrbitError("This invitation link is invalid or has expired. Ask for a new one.", code="invite_invalid", status_code=404)
        return Response({"email": invite.email, "role": invite.role})
    serializer = AcceptInviteSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    invite = services.find_invite(serializer.validated_data["token"])
    if invite is None:
        raise OrbitError("This invitation link is invalid or has expired. Ask for a new one.", code="invite_invalid", status_code=404)
    user = services.accept_invite(invite, serializer.validated_data["name"], serializer.validated_data["password"])
    record("team.joined", f"{user.display_name} joined the team as {user.role}", actor=user, target=user, level="success")
    return _signed_in(user, request, status.HTTP_201_CREATED)
