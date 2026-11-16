from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import Invite, Role, Session, User


class UserSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "email", "name", "display_name", "role", "is_active", "totp_enabled", "date_joined", "last_seen_at"]
        read_only_fields = ["id", "email", "totp_enabled", "date_joined", "last_seen_at"]


class SetupSerializer(serializers.Serializer):
    email = serializers.EmailField()
    name = serializers.CharField(max_length=120)
    password = serializers.CharField(write_only=True)

    def validate_password(self, value):
        validate_password(value)
        return value


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    code = serializers.CharField(required=False, allow_blank=True)


class ProfileSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    current_password = serializers.CharField(required=False, allow_blank=True, write_only=True)
    new_password = serializers.CharField(required=False, allow_blank=True, write_only=True)

    def validate(self, attrs):
        if attrs.get("new_password"):
            user = self.context["request"].user
            if not user.check_password(attrs.get("current_password") or ""):
                raise serializers.ValidationError({"current_password": ["The current password is not right."]})
            validate_password(attrs["new_password"], user)
        return attrs


class CodeSerializer(serializers.Serializer):
    code = serializers.CharField()


class InviteCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=[r for r in Role.values if r != Role.OWNER])


class InviteSerializer(serializers.ModelSerializer):
    created_by = serializers.StringRelatedField()

    class Meta:
        model = Invite
        fields = ["id", "email", "role", "created_by", "created_at", "expires_at", "accepted_at"]


class AcceptInviteSerializer(serializers.Serializer):
    token = serializers.CharField()
    name = serializers.CharField(max_length=120)
    password = serializers.CharField(write_only=True)

    def validate_password(self, value):
        validate_password(value)
        return value


class SessionSerializer(serializers.ModelSerializer):
    current = serializers.SerializerMethodField()

    class Meta:
        model = Session
        fields = ["id", "created_at", "last_used_at", "ip", "user_agent", "current"]

    def get_current(self, obj):
        auth = getattr(self.context.get("request"), "auth", None)
        return bool(auth and auth.pk == obj.pk)
