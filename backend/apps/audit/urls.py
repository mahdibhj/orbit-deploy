from django.urls import path

from . import views

urlpatterns = [path("activity/", views.events, name="activity")]
