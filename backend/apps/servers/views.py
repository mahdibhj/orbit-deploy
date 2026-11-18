from datetime import timedelta

from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.audit.journal import record
from apps.providers.drivers import ProviderError
from apps.providers.models import CloudAccount
from config.exceptions import OrbitError

from . import tasks
from .keys import installation_key
from .models import DEFAULT_FIREWALL, Server
from .serializers import (
    CreateServerSerializer,
    FirewallRuleSerializer,
    ServerSerializer,
)
from .services import metric_dict

BUCKETS = {"1h": (timedelta(hours=1), 1), "6h": (timedelta(hours=6), 5), "24h": (timedelta(hours=24), 15), "7d": (timedelta(days=7), 120)}


class ServerViewSet(viewsets.ModelViewSet):
    serializer_class = ServerSerializer
    write_role = Role.ADMIN
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self):
        qs = Server.objects.select_related("account").exclude(status=Server.Status.DELETED)
        return qs

    def create(self, request, *args, **kwargs):
        serializer = CreateServerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data.get("account"):
            account = CloudAccount.objects.filter(pk=data["account"]).first()
            if account is None:
                raise OrbitError("Unknown cloud account.", code="not_found", status_code=404)
            try:
                size = next((s for s in account.driver().sizes(data["region"]) if s.id == data["size"]), None)
            except ProviderError as exc:
                raise OrbitError(str(exc), code="provider_error", status_code=502) from exc
            if size is None:
                raise OrbitError("This size is not available in that region.", code="invalid")
            server = Server.objects.create(
                name=data["name"],
                provider=account.kind,
                account=account,
                region=data["region"],
                size=size.id,
                vcpus=size.vcpus,
                memory_gb=size.memory_gb,
                disk_gb=size.disk_gb,
                price_monthly=size.price_monthly,
                firewall=DEFAULT_FIREWALL,
                status=Server.Status.PROVISIONING,
                status_message="Creating the machine",
                created_by=request.user,
            )
            record("server.created", f"{request.user.display_name} created server {server.name} ({account.get_kind_display()}, {size.id})", actor=request.user, target=server)
            tasks.provision_server.delay(server.pk)
        else:
            server = Server.objects.create(
                name=data["name"],
                provider=Server.Provider.CUSTOM,
                ipv4=data["ipv4"],
                ssh_user=data["ssh_user"],
                ssh_port=data["ssh_port"],
                firewall=DEFAULT_FIREWALL,
                status=Server.Status.BOOTSTRAPPING,
                status_message="Connecting over SSH",
                created_by=request.user,
            )
            record("server.added", f"{request.user.display_name} added their own server {server.name} ({server.ipv4})", actor=request.user, target=server)
            tasks.bootstrap_server.delay(server.pk)
        server.refresh_from_db()
        return Response(ServerSerializer(server).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        server = self.get_object()
        if "name" in request.data:
            server.name = str(request.data["name"])[:63]
            server.save(update_fields=["name"])
        return Response(ServerSerializer(server).data)

    def destroy(self, request, *args, **kwargs):
        server = self.get_object()
        if server.environments.exists():
            raise OrbitError("Move or delete the environments deployed on this server first.", code="in_use", status_code=409)
        if request.query_params.get("confirm") != server.name:
            raise OrbitError("Type the server's name to confirm.", code="confirm_required")
        record("server.deleting", f"{request.user.display_name} is deleting server {server.name}", actor=request.user, target=server, level="warning")
        tasks.delete_server.delay(server.pk)
        return Response(status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["get"])
    def log(self, request, pk=None):
        return Response({"log": self.get_object().log})

    @action(detail=True, methods=["get"])
    def metrics(self, request, pk=None):
        server = self.get_object()
        window, step = BUCKETS.get(request.query_params.get("range", "1h"), BUCKETS["1h"])
        rows = list(server.metrics.filter(created_at__gte=timezone.now() - window).order_by("created_at"))
        points = [metric_dict(m) for m in rows[::step]] if step > 1 else [metric_dict(m) for m in rows]
        latest = rows[-1] if rows else None
        return Response({"points": points, "containers": latest.containers if latest else []})

    @action(detail=True, methods=["post"])
    def collect(self, request, pk=None):
        tasks.collect_metrics.delay(self.get_object().pk)
        return Response(status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["post"])
    def resize(self, request, pk=None):
        server = self.get_object()
        if not server.managed:
            raise OrbitError("Only servers created through a cloud account can be resized from Orbit.", code="not_managed")
        if server.status != Server.Status.READY:
            raise OrbitError("The server must be ready to be resized.", code="busy", status_code=409)
        size_id = request.data.get("size")
        try:
            size = next((s for s in server.account.driver().sizes(server.region) if s.id == size_id), None)
        except ProviderError as exc:
            raise OrbitError(str(exc), code="provider_error", status_code=502) from exc
        if size is None:
            raise OrbitError("This size is not available in the server's region.", code="invalid")
        if size.disk_gb < server.disk_gb:
            raise OrbitError(
                f"{size.id} has a smaller disk ({size.disk_gb} GB) than this server ({server.disk_gb} GB). Clouds cannot shrink a disk.",
                code="disk_too_small",
            )
        specs = {"vcpus": size.vcpus, "memory_gb": size.memory_gb, "price_monthly": size.price_monthly}
        if server.provider == Server.Provider.OVH:
            # OVH grows the disk to the new flavor's: from then on, smaller flavors are out of reach.
            specs["disk_gb"] = max(size.disk_gb, server.disk_gb)
        record("server.resizing", f"{request.user.display_name} is resizing {server.name} to {size.id}", actor=request.user, target=server)
        tasks.resize_server.delay(server.pk, size.id, specs)
        return Response(status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["post"])
    def reboot(self, request, pk=None):
        server = self.get_object()
        record("server.reboot", f"{request.user.display_name} rebooted {server.name}", actor=request.user, target=server)
        tasks.reboot_server.delay(server.pk)
        return Response(status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        """Runs the setup again (after fixing what the error said: a missing key, a closed port)."""
        server = self.get_object()
        if server.status not in (Server.Status.ERROR, Server.Status.UNREACHABLE, Server.Status.READY):
            raise OrbitError("The server is busy.", code="busy", status_code=409)
        Server.objects.filter(pk=server.pk).update(status=Server.Status.BOOTSTRAPPING, status_message="Retrying", error="")
        if server.managed and not server.ipv4:
            tasks.provision_server.delay(server.pk)
        elif server.managed:
            tasks.finish_bootstrap.delay(server.pk)
        else:
            tasks.bootstrap_server.delay(server.pk)
        server.refresh_from_db()
        return Response(ServerSerializer(server).data)

    @action(detail=True, methods=["post"], url_path="forget-host-key")
    def forget_host_key(self, request, pk=None):
        server = self.get_object()
        Server.objects.filter(pk=server.pk).update(host_key="")
        record("server.host_key_cleared", f"{request.user.display_name} cleared the pinned SSH host key of {server.name}", actor=request.user, target=server, level="warning")
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["get", "put"])
    def firewall(self, request, pk=None):
        server = self.get_object()
        if request.method == "GET":
            return Response(server.firewall)
        serializer = FirewallRuleSerializer(data=request.data, many=True)
        serializer.is_valid(raise_exception=True)
        rules = serializer.validated_data
        if not any(r["port"] == str(server.ssh_port) for r in rules):
            raise OrbitError(f"Keep a rule for SSH (port {server.ssh_port}): Orbit manages the server through it.", code="ssh_required")
        server.firewall = rules
        server.save(update_fields=["firewall"])
        tasks.apply_firewall.delay(server.pk)
        return Response(server.firewall)


@api_view(["GET"])
def ssh_key(request):
    key = installation_key()
    command = f"mkdir -p ~/.ssh && echo '{key.public_key}' >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
    return Response({"public_key": key.public_key, "fingerprint": key.fingerprint, "install_command": command})
