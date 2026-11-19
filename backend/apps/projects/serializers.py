import re

from django.utils.text import slugify
from rest_framework import serializers

from apps.servers.models import Server

from . import templates
from .models import Environment, Project, Variable

DOMAIN = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
REPO = re.compile(r"^(https://[\w.-]+/[\w./-]+?(\.git)?|git@[\w.-]+:[\w./-]+?(\.git)?|ssh://[\w@.:/-]+)$")


def unique_slug(model, base, **scope):
    slug = slugify(base)[:36] or "app"
    candidate, n = slug, 2
    while model.objects.filter(slug=candidate, **scope).exists():
        candidate = f"{slug}-{n}"
        n += 1
    return candidate


def deployment_summary(d):
    if d is None:
        return None
    return {
        "id": d.id, "number": d.number, "status": d.status, "commit_sha": d.commit_sha, "commit_message": d.commit_message,
        "created_at": d.created_at.isoformat(), "finished_at": d.finished_at.isoformat() if d.finished_at else None,
        "trigger": d.trigger,
    }


class EnvironmentSerializer(serializers.ModelSerializer):
    server_name = serializers.CharField(source="server.name", read_only=True, default=None)
    server_ip = serializers.CharField(source="server.ipv4", read_only=True, default=None)
    server_status = serializers.CharField(source="server.status", read_only=True, default=None)
    server_simulated = serializers.BooleanField(source="server.simulated", read_only=True, default=False)
    project_name = serializers.CharField(source="project.name", read_only=True)
    project_slug = serializers.CharField(source="project.slug", read_only=True)
    url = serializers.CharField(read_only=True)
    path = serializers.CharField(read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    current = serializers.SerializerMethodField()
    last = serializers.SerializerMethodField()
    variable_count = serializers.SerializerMethodField()

    class Meta:
        model = Environment
        fields = [
            "id", "project", "project_name", "project_slug", "name", "slug", "kind", "server", "server_name", "server_ip",
            "server_status", "server_simulated", "branch", "domain", "url", "path", "ci_mode", "health_path",
            "pre_deploy_backup", "test_command", "rollback_on_failure", "compose_project_name", "services", "status",
            "status_label", "current", "last", "dns_ok", "dns_checked_at", "created_at", "variable_count",
        ]
        read_only_fields = ["slug", "compose_project_name", "services", "status", "dns_ok", "dns_checked_at", "created_at"]

    def get_current(self, obj):
        return deployment_summary(obj.current_deployment)

    def get_last(self, obj):
        return deployment_summary(obj.deployments.order_by("-created_at").first())

    def get_variable_count(self, obj):
        return obj.variables.count()

    def validate_domain(self, value):
        value = (value or "").strip().lower().removeprefix("https://").removeprefix("http://").rstrip("/")
        if value and not DOMAIN.match(value):
            raise serializers.ValidationError("Enter a domain like www.example.com (no https://, no path).")
        return value

    def validate_server(self, value):
        if value is not None and value.status == Server.Status.DELETED:
            raise serializers.ValidationError("This server was deleted.")
        return value

    def create(self, validated_data):
        project = validated_data["project"]
        validated_data["slug"] = unique_slug(Environment, validated_data["name"], project=project)
        template = templates.get(project.template)
        validated_data.setdefault("health_path", template["health_path"])
        validated_data["services"] = templates.default_services(project.template)
        return super().create(validated_data)


class ProjectSerializer(serializers.ModelSerializer):
    environments = EnvironmentSerializer(many=True, read_only=True)
    template_label = serializers.SerializerMethodField()
    uses_ssh_git = serializers.BooleanField(read_only=True)

    class Meta:
        model = Project
        fields = [
            "id", "name", "slug", "description", "template", "template_label", "color", "repo_url", "default_branch",
            "compose_files", "deploy_key_public", "uses_ssh_git", "created_at", "environments",
        ]
        read_only_fields = ["slug", "deploy_key_public", "created_at"]

    def get_template_label(self, obj):
        return templates.get(obj.template)["label"]

    def validate_template(self, value):
        if value not in templates.TEMPLATES:
            raise serializers.ValidationError("Unknown template.")
        return value

    def validate_repo_url(self, value):
        value = (value or "").strip()
        if value and not REPO.match(value):
            raise serializers.ValidationError("Use https://github.com/owner/repo or git@github.com:owner/repo.git")
        return value

    def validate_compose_files(self, value):
        if not isinstance(value, list) or not all(isinstance(v, str) and v and ".." not in v and not v.startswith("/") for v in value):
            raise serializers.ValidationError("A list of compose file paths, relative to the repository root.")
        return value

    def create(self, validated_data):
        validated_data["slug"] = unique_slug(Project, validated_data["name"])
        if not validated_data.get("compose_files"):
            validated_data["compose_files"] = templates.get(validated_data.get("template", "compose"))["compose_files"]
        project = Project(**validated_data)
        project.rotate_hook_secrets()
        project.save()
        if project.uses_ssh_git:
            from .git import ensure_deploy_key

            ensure_deploy_key(project)
        return project

    def update(self, instance, validated_data):
        project = super().update(instance, validated_data)
        if project.uses_ssh_git:
            from .git import ensure_deploy_key

            ensure_deploy_key(project)
        return project


class VariableSerializer(serializers.ModelSerializer):
    value = serializers.SerializerMethodField()
    preview = serializers.SerializerMethodField()

    class Meta:
        model = Variable
        fields = ["key", "value", "preview", "is_secret", "source", "updated_at"]

    def get_value(self, obj):
        return None if obj.is_secret else obj.value

    def get_preview(self, obj):
        if not obj.is_secret:
            return obj.value
        if not obj.value:
            return ""
        return "•" * 8 + (obj.value[-4:] if len(obj.value) > 12 else "")


class VariableWriteSerializer(serializers.Serializer):
    key = serializers.RegexField(r"^[A-Za-z_][A-Za-z0-9_]*$", max_length=120)
    value = serializers.CharField(allow_blank=True, required=False, trim_whitespace=False)
    is_secret = serializers.BooleanField(required=False)
    source = serializers.ChoiceField(choices=Variable.Source.choices, required=False)
