from rest_framework.routers import SimpleRouter

from .views import ChannelViewSet

router = SimpleRouter()
router.register("notifications/channels", ChannelViewSet, basename="channel")

urlpatterns = router.urls
