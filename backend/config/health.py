"""Liveness/readiness endpoint: unauthenticated and unthrottled (the container healthcheck holds no token). It reports
the database, because a backend that answers while its database is gone is the state a healthcheck exists to catch."""

from django.db import connection
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        database = "ok"
    except Exception:  # noqa: BLE001 - the reason belongs in the logs, not the body
        database = "error"
    return Response({"status": "ok" if database == "ok" else "degraded", "database": database})
