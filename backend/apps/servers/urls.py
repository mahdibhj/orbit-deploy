from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("servers", views.ServerViewSet, basename="server")

urlpatterns = [path("ssh-key/", views.ssh_key), *router.urls]
