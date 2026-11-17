from django.contrib import admin

from .models import CloudAccount


@admin.register(CloudAccount)
class CloudAccountAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "account_label", "verified_at"]
    exclude = ["credentials"]
