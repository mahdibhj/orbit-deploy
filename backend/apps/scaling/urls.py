from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("scaling/rules", views.RuleViewSet, basename="autoscale-rule")

urlpatterns = [path("environments/<int:pk>/scaling/", views.environment_scaling), *router.urls]
