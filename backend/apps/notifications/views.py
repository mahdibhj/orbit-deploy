from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.models import Role
from config.exceptions import OrbitError

from .models import NOTIFIABLE_EVENTS, Channel
from .services import send


class ChannelSerializer(serializers.ModelSerializer):
    url = serializers.CharField(write_only=True, required=False)
    url_hint = serializers.SerializerMethodField()

    class Meta:
        model = Channel
        fields = ["id", "name", "kind", "url", "url_hint", "events", "enabled", "created_at", "last_error"]
        read_only_fields = ["created_at", "last_error"]

    def get_url_hint(self, obj):
        return (obj.url[:28] + "…") if obj.url else ""

    def validate_events(self, value):
        unknown = [e for e in value if e not in NOTIFIABLE_EVENTS]
        if unknown:
            raise serializers.ValidationError(f"Unknown events: {', '.join(unknown)}")
        return value

    def validate(self, attrs):
        if self.instance is None and not attrs.get("url"):
            raise serializers.ValidationError({"url": ["Paste the webhook URL."]})
        url = attrs.get("url")
        if url and not url.startswith("https://"):
            raise serializers.ValidationError({"url": ["The webhook URL must start with https://"]})
        return attrs


class ChannelViewSet(viewsets.ModelViewSet):
    queryset = Channel.objects.all()
    serializer_class = ChannelSerializer
    write_role = Role.ADMIN

    def list(self, request, *args, **kwargs):
        data = ChannelSerializer(self.get_queryset(), many=True).data
        return Response({"channels": data, "events": NOTIFIABLE_EVENTS})

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        channel = self.get_object()
        try:
            send(channel, "test", "success", "Orbit can reach this channel. Notifications will arrive here.")
        except Exception as exc:  # noqa: BLE001
            raise OrbitError(f"The channel did not accept the message: {exc}", code="channel_failed") from exc
        return Response({"ok": True})
