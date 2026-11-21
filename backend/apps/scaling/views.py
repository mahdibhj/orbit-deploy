from rest_framework import serializers, status, viewsets
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.audit.journal import record
from apps.projects.models import Environment
from config.exceptions import OrbitError

from .models import AutoscaleRule, ScalingEvent
from .services import MAX_REPLICAS, request_scale, service_load


class RuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = AutoscaleRule
        fields = [
            "id", "environment", "service", "metric", "scale_up_above", "scale_down_below", "min_replicas", "max_replicas",
            "sustained_minutes", "cooldown_minutes", "enabled", "last_action_at",
        ]
        read_only_fields = ["last_action_at"]

    def validate(self, attrs):
        env = attrs.get("environment") or self.instance.environment
        service = attrs.get("service") or self.instance.service
        spec = next((s for s in env.services if s["name"] == service), None)
        if spec is None or not spec.get("scalable"):
            raise serializers.ValidationError({"service": ["This service cannot run several copies."]})
        lo = attrs.get("min_replicas", getattr(self.instance, "min_replicas", 1))
        hi = attrs.get("max_replicas", getattr(self.instance, "max_replicas", 4))
        if not 1 <= lo <= hi <= MAX_REPLICAS:
            raise serializers.ValidationError({"max_replicas": [f"Need 1 ≤ minimum ≤ maximum ≤ {MAX_REPLICAS}."]})
        down = attrs.get("scale_down_below", getattr(self.instance, "scale_down_below", 20))
        up = attrs.get("scale_up_above", getattr(self.instance, "scale_up_above", 70))
        if not down + 15 <= up <= 100:
            raise serializers.ValidationError({"scale_up_above": ["Keep at least 15 points between the two thresholds, or it will flap."]})
        return attrs


class RuleViewSet(viewsets.ModelViewSet):
    serializer_class = RuleSerializer
    write_role = Role.ADMIN

    def get_queryset(self):
        qs = AutoscaleRule.objects.select_related("environment")
        if env := self.request.query_params.get("environment"):
            qs = qs.filter(environment_id=env)
        return qs

    def perform_create(self, serializer):
        rule = serializer.save()
        record("scaling.rule", f"{self.request.user.display_name} set autoscaling for {rule.service} of {rule.environment} ({rule.min_replicas}–{rule.max_replicas} copies)", actor=self.request.user, target=rule.environment, project_id=rule.environment.project_id)


class EventSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = ScalingEvent
        fields = ["id", "kind", "service", "from_replicas", "to_replicas", "reason", "automatic", "status", "error", "actor_name", "created_at"]

    def get_actor_name(self, obj):
        return obj.actor.display_name if obj.actor_id else None


@api_view(["GET", "POST"])
def environment_scaling(request, pk):
    env = Environment.objects.select_related("server", "project").filter(pk=pk).first()
    if env is None:
        raise OrbitError("No such environment.", code="not_found", status_code=404)
    if request.method == "POST":
        if not request.user.has_role(Role.DEVELOPER):
            raise OrbitError("Your role does not allow scaling.", code="forbidden", status_code=403)
        try:
            replicas = int(request.data.get("replicas"))
        except (TypeError, ValueError) as exc:
            raise OrbitError("How many copies?", code="invalid") from exc
        event = request_scale(env, str(request.data.get("service", "")), replicas, actor=request.user, reason="set by hand")
        return Response(EventSerializer(event).data if event else {"unchanged": True}, status=status.HTTP_202_ACCEPTED)

    services = []
    for spec in env.services:
        load = None
        if env.server is not None and spec.get("scalable"):
            per_copy, _machine = service_load(env, spec["name"], "cpu", 10)
            load = round(per_copy, 1) if per_copy is not None else None
        services.append({**spec, "cpu_per_copy": load})
    _svc, machine_cpu = service_load(env, "", "cpu", 10) if env.server else (None, None)
    _svc, machine_mem = service_load(env, "", "memory", 10) if env.server else (None, None)
    return Response(
        {
            "services": services,
            "rules": RuleSerializer(env.autoscale_rules.all(), many=True).data,
            "events": EventSerializer(env.scaling_events.select_related("actor")[:30], many=True).data,
            "server": {
                "id": env.server_id, "name": env.server.name if env.server else None, "size": env.server.size if env.server else None,
                "vcpus": env.server.vcpus if env.server else 0, "memory_gb": env.server.memory_gb if env.server else 0,
                "managed": env.server.managed if env.server else False,
                "cpu": round(machine_cpu, 1) if machine_cpu is not None else None,
                "memory": round(machine_mem, 1) if machine_mem is not None else None,
            },
            "max_replicas": MAX_REPLICAS,
        }
    )
