from django.contrib.auth.views import LogoutView
from django.urls import path

from .views import EmailLoginView, OrganizersView, SignUpView

urlpatterns = [
    path("signup/", SignUpView.as_view(), name="signup"),
    path("login/", EmailLoginView.as_view(), name="login"),
    path("organizers/", OrganizersView.as_view(), name="organizers"),
    path("logout/", LogoutView.as_view(), name="logout"),
]
