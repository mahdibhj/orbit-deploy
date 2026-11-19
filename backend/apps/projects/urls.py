from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("projects", views.ProjectViewSet, basename="project")
router.register("environments", views.EnvironmentViewSet, basename="environment")

urlpatterns = [
    path("overview/", views.overview),
    path("launch/", views.launch),
    path("projects/templates/", views.template_list),
    path("projects/env-preview/", views.env_preview),
    *router.urls,
]
