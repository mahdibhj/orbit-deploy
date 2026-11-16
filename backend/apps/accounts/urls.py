from django.urls import path

from . import views

urlpatterns = [
    path("auth/status/", views.auth_status),
    path("auth/setup/", views.setup),
    path("auth/login/", views.login),
    path("auth/logout/", views.logout),
    path("auth/me/", views.me),
    path("auth/sessions/", views.my_sessions),
    path("auth/mfa/enroll/", views.mfa_enroll),
    path("auth/mfa/confirm/", views.mfa_confirm),
    path("auth/mfa/disable/", views.mfa_disable),
    path("auth/invite/", views.accept_invite),
    path("team/members/", views.members),
    path("team/members/<int:pk>/", views.member_detail),
    path("team/invites/", views.invites),
    path("team/invites/<int:pk>/", views.invite_detail),
]
