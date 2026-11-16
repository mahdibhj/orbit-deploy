from django.contrib import admin

from .models import Invite, Session, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ["email", "name", "role", "is_active", "totp_enabled", "last_seen_at"]
    list_filter = ["role", "is_active"]
    search_fields = ["email", "name"]
    exclude = ["password", "totp_secret"]


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    list_display = ["user", "created_at", "last_used_at", "ip", "revoked_at"]
    exclude = ["token_hash"]


@admin.register(Invite)
class InviteAdmin(admin.ModelAdmin):
    list_display = ["email", "role", "created_at", "expires_at", "accepted_at"]
    exclude = ["token_hash"]
