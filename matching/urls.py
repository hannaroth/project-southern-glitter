from django.urls import path

from .views import PlanView

app_name = "matching"

urlpatterns = [
    path("dinners/<int:pk>/plan/", PlanView.as_view(), name="plan"),
]
