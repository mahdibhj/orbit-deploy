from rest_framework import serializers

from .models import Deployment, Step


class StepSerializer(serializers.ModelSerializer):
    class Meta:
        model = Step
        fields = ["key", "name", "position", "status", "started_at", "finished_at"]


class DeploymentListSerializer(serializers.ModelSerializer):
    environment_name = serializers.CharField(source="environment.name", read_only=True)
    project_id = serializers.IntegerField(source="environment.project_id", read_only=True)
    project_name = serializers.CharField(source="environment.project.name", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    trigger_label = serializers.CharField(source="get_trigger_display", read_only=True)
    duration = serializers.FloatField(read_only=True)

    class Meta:
        model = Deployment
        fields = [
            "id", "number", "environment", "environment_name", "project_id", "project_name", "status", "status_label",
            "trigger", "trigger_label", "branch", "commit_sha", "commit_message", "commit_author", "previous_sha",
            "created_by_name", "created_at", "started_at", "finished_at", "duration", "error",
        ]

    def get_created_by_name(self, obj):
        return obj.created_by.display_name if obj.created_by_id else None


class DeploymentSerializer(DeploymentListSerializer):
    steps = StepSerializer(many=True, read_only=True)
    domain = serializers.CharField(source="environment.domain", read_only=True)
    server_name = serializers.CharField(source="environment.server.name", read_only=True, default=None)
    repo_url = serializers.CharField(source="environment.project.repo_url", read_only=True)
    is_current = serializers.SerializerMethodField()
    promoted_from = serializers.SerializerMethodField()

    class Meta(DeploymentListSerializer.Meta):
        fields = [*DeploymentListSerializer.Meta.fields, "steps", "domain", "server_name", "repo_url", "is_current", "rollback_of", "promoted_from"]

    def get_promoted_from(self, obj):
        source = obj.promoted_from
        if source is None:
            return None
        return {"id": source.pk, "number": source.number, "environment": source.environment_id, "environment_name": source.environment.name}

    def get_is_current(self, obj):
        return obj.environment.current_deployment_id == obj.pk
