from django.urls import path

from . import hooks, views

urlpatterns = [
    path("hooks/reference/<str:token>/blobs", hooks.blobs),
    path("hooks/reference/<str:token>/releases", hooks.releases),
    path("hooks/reference/<str:token>/releases/<int:release_id>/", hooks.release_status),
    path("projects/<int:pk>/reference/", views.project_reference),
    path("projects/<int:pk>/reference/rotate-token/", views.rotate_token),
    path("environments/<int:pk>/reference/", views.environment_reference),
    path("environments/<int:pk>/reference/sync/", views.environment_sync),
    path("reference-syncs/<int:pk>/", views.sync_detail),
]
