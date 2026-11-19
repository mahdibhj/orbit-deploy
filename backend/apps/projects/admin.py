from django.contrib import admin

from .models import Environment, Project


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "template", "repo_url"]
    exclude = ["deploy_key_private", "webhook_secret", "deploy_hook_token", "deploy_hook_hash"]


@admin.register(Environment)
class EnvironmentAdmin(admin.ModelAdmin):
    list_display = ["project", "name", "server", "branch", "domain", "status"]
