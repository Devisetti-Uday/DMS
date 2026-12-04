from django.urls import path
from accounts.views import (
    LoginView,
    LogoutView,
    ProfileView,
    SessionValidateView,
)

urlpatterns = [
    path("login/", LoginView.as_view(), name="auth-login"),
    path("session/", SessionValidateView.as_view(), name="auth-session"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("profile/", ProfileView.as_view(), name="auth-profile"),
]
