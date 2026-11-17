from rest_framework.routers import SimpleRouter

from .views import CloudAccountViewSet

router = SimpleRouter()
router.register("providers", CloudAccountViewSet, basename="provider")

urlpatterns = router.urls
