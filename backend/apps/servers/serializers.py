import ipaddress
import re

from rest_framework import serializers

from .models import Server

NAME = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


class ServerSerializer(serializers.ModelSerializer):
    provider_label = serializers.CharField(source="get_provider_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True, default=None)
    simulated = serializers.BooleanField(read_only=True)
    managed = serializers.BooleanField(read_only=True)
    environments = serializers.SerializerMethodField()
    latest = serializers.SerializerMethodField()

    class Meta:
        model = Server
        fields = [
            "id", "name", "provider", "provider_label", "account", "account_name", "provider_id", "region", "size",
            "vcpus", "memory_gb", "disk_gb", "price_monthly", "ipv4", "ipv6", "ssh_user", "ssh_port", "status",
            "status_label", "status_message", "error", "os_name", "docker_version", "firewall", "created_at",
            "ready_at", "last_seen_at", "simulated", "managed", "environments", "latest",
        ]
        read_only_fields = [
            "provider_id", "vcpus", "memory_gb", "disk_gb", "price_monthly", "status", "status_message", "error",
            "os_name", "docker_version", "firewall", "created_at", "ready_at", "last_seen_at",
        ]

    def get_environments(self, obj):
        return [
            {"id": e.id, "name": e.name, "project_id": e.project_id, "project": e.project.name}
            for e in obj.environments.select_related("project").all()
        ]

    def get_latest(self, obj):
        m = obj.metrics.only("cpu_percent", "memory_percent", "disk_percent", "created_at").first()
        if m is None:
            return None
        return {"cpu": m.cpu_percent, "memory": m.memory_percent, "disk": m.disk_percent, "t": m.created_at.isoformat()}


class CreateServerSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=63)
    account = serializers.IntegerField(required=False, allow_null=True)
    region = serializers.CharField(required=False, allow_blank=True)
    size = serializers.CharField(required=False, allow_blank=True)
    # A server you bring yourself.
    ipv4 = serializers.CharField(required=False, allow_blank=True)
    ssh_user = serializers.CharField(required=False, default="root")
    ssh_port = serializers.IntegerField(required=False, default=22, min_value=1, max_value=65535)

    def validate_name(self, value):
        value = value.strip().lower().replace(" ", "-")
        if not NAME.match(value):
            raise serializers.ValidationError("Use lowercase letters, digits and dashes (it becomes the machine's hostname).")
        if Server.objects.filter(name=value).exclude(status=Server.Status.DELETED).exists():
            raise serializers.ValidationError("A server already has this name.")
        return value

    def validate(self, attrs):
        if attrs.get("account"):
            if not attrs.get("region") or not attrs.get("size"):
                raise serializers.ValidationError({"size": ["Choose a region and a size."]})
        else:
            try:
                ip = ipaddress.ip_address((attrs.get("ipv4") or "").strip())
            except ValueError as exc:
                raise serializers.ValidationError({"ipv4": ["Enter the server's public IPv4 address."]}) from exc
            if ip.is_private or ip.is_loopback:
                # Allowed (a server on the same private network as Orbit), but worth saying.
                attrs["private_ip"] = True
            attrs["ipv4"] = str(ip)
        return attrs


class FirewallRuleSerializer(serializers.Serializer):
    port = serializers.RegexField(r"^\d{1,5}(-\d{1,5})?$")
    protocol = serializers.ChoiceField(choices=["tcp", "udp"], default="tcp")
    source = serializers.CharField(default="any")
    label = serializers.CharField(required=False, allow_blank=True, max_length=120)

    def validate_source(self, value):
        value = value.strip() or "any"
        if value != "any":
            try:
                ipaddress.ip_network(value, strict=False)
            except ValueError as exc:
                raise serializers.ValidationError("Use “any”, an address (1.2.3.4) or a range (1.2.3.0/24).") from exc
        return value
