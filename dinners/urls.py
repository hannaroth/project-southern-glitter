from django.urls import path

from .views import DinnerDetailView, calendar_file

app_name = "dinners"

urlpatterns = [
    path("dinners/<int:pk>/", DinnerDetailView.as_view(), name="detail"),
    path("dinners/<int:pk>/calendar.ics", calendar_file, name="calendar"),
]
