from django.contrib import admin

from .models import Server


@admin.register(Server)
class ServerAdmin(admin.ModelAdmin):
    list_display = ["name", "provider", "region", "size", "ipv4", "status", "last_seen_at"]
    list_filter = ["provider", "status"]
    readonly_fields = ["log"]
