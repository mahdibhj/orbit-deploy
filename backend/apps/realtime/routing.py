from django.urls import path

from . import consumers

websocket_urlpatterns = [
    path("ws/activity/", consumers.ActivityConsumer.as_asgi()),
    path("ws/deployments/<int:pk>/", consumers.DeploymentConsumer.as_asgi()),
    path("ws/servers/<int:pk>/", consumers.ServerConsumer.as_asgi()),
]
