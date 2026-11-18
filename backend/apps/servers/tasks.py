from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from . import services
from .models import Server, ServerMetric


def _server(pk):
    return Server.objects.select_related("account").filter(pk=pk).first()


@shared_task
def provision_server(server_id):
    if server := _server(server_id):
        services.provision(server)


@shared_task
def bootstrap_server(server_id):
    if server := _server(server_id):
        services.bootstrap_custom(server)


@shared_task
def finish_bootstrap(server_id):
    """A cloud machine that exists already: wait for its bootstrap again (after a timeout, or once fixed by hand)."""
    if server := _server(server_id):
        try:
            services.wait_for_bootstrap(server, timeout=600)
        except Exception as exc:  # noqa: BLE001
            services.fail(server, str(exc))
            return
        services.mark_ready(server)


@shared_task
def resize_server(server_id, size, specs):
    if server := _server(server_id):
        services.resize(server, size, specs)


@shared_task
def reboot_server(server_id):
    if server := _server(server_id):
        services.reboot(server)


@shared_task
def delete_server(server_id):
    if server := _server(server_id):
        services.destroy(server)


@shared_task
def apply_firewall(server_id):
    if server := _server(server_id):
        try:
            services.apply_firewall(server)
        except Exception as exc:  # noqa: BLE001
            services.log(server, f"ERROR: firewall not applied: {exc}")


@shared_task
def collect_metrics(server_id):
    if server := _server(server_id):
        services.collect(server)


@shared_task
def collect_all_metrics():
    for pk in Server.objects.filter(status__in=[Server.Status.READY, Server.Status.UNREACHABLE]).values_list("pk", flat=True):
        collect_metrics.delay(pk)


@shared_task
def prune_metrics():
    # One sample a minute for 7 days is ~10k rows a server: enough for every chart Orbit draws.
    ServerMetric.objects.filter(created_at__lt=timezone.now() - timedelta(days=7)).delete()
