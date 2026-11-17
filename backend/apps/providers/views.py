from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.audit.journal import record
from config.exceptions import OrbitError

from .drivers import ProviderError, get_driver
from .models import CloudAccount, ProviderKind

REQUIRED_CREDENTIALS = {
    ProviderKind.HETZNER: ["token"],
    ProviderKind.DIGITALOCEAN: ["token"],
    ProviderKind.AWS: ["access_key_id", "secret_access_key"],
    ProviderKind.OVH: ["application_key", "application_secret", "consumer_key", "project_id"],
    ProviderKind.DEMO: [],
}


def in_markets(regions):
    """Only the regions in the countries you sell to (ORBIT_MARKETS), in that order. Never an empty list: a provider
    with no region there still shows what it has."""
    markets = [m.upper() for m in settings.ORBIT_MARKETS]
    if not markets:
        return regions
    kept = [r for r in regions if (r.country or "").upper() in markets]
    return sorted(kept, key=lambda r: markets.index(r.country.upper())) or regions


class CloudAccountSerializer(serializers.ModelSerializer):
    credentials = serializers.DictField(child=serializers.CharField(allow_blank=True), write_only=True, required=False)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    server_count = serializers.SerializerMethodField()
    simulated = serializers.SerializerMethodField()

    class Meta:
        model = CloudAccount
        fields = [
            "id", "name", "kind", "kind_label", "credentials", "default_region", "created_at", "verified_at",
            "account_label", "server_count", "simulated",
        ]
        read_only_fields = ["created_at", "verified_at", "account_label"]

    def get_server_count(self, obj):
        return obj.servers.exclude(status="deleted").count()

    def get_simulated(self, obj):
        return obj.kind == ProviderKind.DEMO

    def validate(self, attrs):
        kind = attrs.get("kind") or (self.instance.kind if self.instance else None)
        if kind == ProviderKind.DEMO and not settings.ORBIT_ALLOW_DEMO:
            raise serializers.ValidationError({"kind": ["The demo cloud is switched off on this installation."]})
        credentials = {k: v.strip() for k, v in (attrs.get("credentials") or {}).items()}
        if self.instance is None or "credentials" in attrs:
            missing = [k for k in REQUIRED_CREDENTIALS.get(kind, []) if not credentials.get(k)]
            if missing:
                raise serializers.ValidationError({"credentials": [f"Missing: {', '.join(missing)}"]})
            try:
                label = get_driver(kind, credentials).verify()
            except ProviderError as exc:
                raise serializers.ValidationError({"credentials": [str(exc)]}) from exc
            attrs["credentials"] = credentials
            attrs["account_label"] = label
            attrs["verified_at"] = timezone.now()
        return attrs


class CloudAccountViewSet(viewsets.ModelViewSet):
    queryset = CloudAccount.objects.all()
    serializer_class = CloudAccountSerializer
    write_role = Role.ADMIN

    def perform_create(self, serializer):
        account = serializer.save(created_by=self.request.user)
        record("provider.connected", f"Connected {account.get_kind_display()} as “{account.name}”", actor=self.request.user, target=account, level="success")

    def destroy(self, request, *args, **kwargs):
        account = self.get_object()
        if account.servers.exclude(status="deleted").exists():
            raise OrbitError("Delete or move the servers of this account first.", code="in_use", status_code=409)
        record("provider.removed", f"Disconnected “{account.name}”", actor=request.user, target=account, level="warning")
        account.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _catalog(self, account, what, region=None):
        key = f"catalog:{account.pk}:{what}:{region or ''}"
        cached = cache.get(key)
        if cached is not None:
            return cached
        try:
            driver = account.driver()
            items = in_markets(driver.regions()) if what == "regions" else driver.sizes(region)
            data = [r.as_dict() for r in items]
        except ProviderError as exc:
            raise OrbitError(str(exc), code="provider_error", status_code=502) from exc
        cache.set(key, data, 3600)
        return data

    @action(detail=True, methods=["get"])
    def regions(self, request, pk=None):
        return Response(self._catalog(self.get_object(), "regions"))

    @action(detail=True, methods=["get"])
    def sizes(self, request, pk=None):
        return Response(self._catalog(self.get_object(), "sizes", request.query_params.get("region")))

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        account = self.get_object()
        try:
            account.account_label = account.driver().verify()
        except ProviderError as exc:
            raise OrbitError(str(exc), code="provider_error", status_code=502) from exc
        account.verified_at = timezone.now()
        account.save(update_fields=["account_label", "verified_at"])
        return Response(CloudAccountSerializer(account).data)
