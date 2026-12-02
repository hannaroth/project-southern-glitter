from django.contrib import admin
from django.urls import include, path

from dinners.views import HomeView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("abtest.urls")),
    path("", HomeView.as_view(), name="home"),
    path("", include("dinners.urls")),
    path("", include("accounts.urls")),
    path("", include("teams.urls")),
    path("", include("recipes.urls")),
    path("", include("matching.urls")),
]
