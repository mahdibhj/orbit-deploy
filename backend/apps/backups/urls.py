from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("storage", views.StorageTargetViewSet, basename="storage")

urlpatterns = [
    path("backups/", views.backup_list),
    path("backups/<int:pk>/", views.backup_detail),
    path("backups/<int:pk>/restore/", views.backup_restore),
    path("backups/<int:pk>/download/", views.backup_download),
    path("environments/<int:environment_id>/backup-policy/", views.policy),
    path("environments/<int:environment_id>/backups/", views.backup_create),
    *router.urls,
]
