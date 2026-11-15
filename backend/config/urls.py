"""Root URL configuration. Every app mounts under `/api/v1/` and owns its `urls.py`.

Only `/api/v1/hooks/` (Git webhooks, the CI deploy hook) and `/ws/` are published by the proxy; everything else is
reached by the Next server alone, over the private network."""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from config.health import health

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", health, name="health"),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.audit.urls")),
    path("api/v1/", include("apps.notifications.urls")),
    path("api/v1/", include("apps.providers.urls")),
    path("api/v1/", include("apps.servers.urls")),
    path("api/v1/", include("apps.projects.urls")),
    path("api/v1/", include("apps.deployments.urls")),
    path("api/v1/", include("apps.backups.urls")),
    path("api/v1/", include("apps.refdata.urls")),
    path("api/v1/", include("apps.scaling.urls")),
]

if settings.DEBUG or settings.EXPOSE_API_DOCS:
    urlpatterns += [
        path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
        path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    ]
