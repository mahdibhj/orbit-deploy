from django.urls import path
from rest_framework.routers import SimpleRouter

from . import hooks, views

router = SimpleRouter()
router.register("deployments", views.DeploymentViewSet, basename="deployment")

urlpatterns = [
    path("hooks/git/<int:project_id>/", hooks.git_webhook),
    path("hooks/deploy/<str:token>", hooks.deploy_hook),
    path("hooks/deploy/<str:token>/status/<int:deployment_id>/", hooks.deploy_hook_status),
    path("environments/<int:pk>/deploy/", views.deploy_environment),
    path("environments/<int:pk>/promotion/", views.promotion_preview),
    path("environments/<int:pk>/promote/", views.promote_environment),
    path("environments/<int:pk>/logs/", views.service_logs),
    path("environments/<int:pk>/containers/", views.service_status),
    path("environments/<int:pk>/restart/", views.restart_service),
    path("environments/<int:pk>/stop/", views.stop_environment),
    *router.urls,
]
