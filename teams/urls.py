from django.urls import path

from . import views

app_name = "teams"

urlpatterns = [
    path("dinners/<int:pk>/signup/", views.signup, name="signup"),
    path("teams/<int:pk>/", views.detail, name="detail"),
    path("teams/<int:pk>/cancel/", views.cancel, name="cancel"),
    path("teams/<int:pk>/vibe/", views.change_vibe, name="vibe"),
    path("teams/join/<str:token>/", views.accept, name="accept"),
]
