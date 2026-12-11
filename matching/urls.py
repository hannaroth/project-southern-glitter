from django.urls import path

from .views import EvaluationView, MyDinnerView, PlanView, ReplaceTeamView

app_name = "matching"

urlpatterns = [
    path("dinners/<int:pk>/plan/", PlanView.as_view(), name="plan"),
    path("dinners/<int:pk>/plan/replace/", ReplaceTeamView.as_view(), name="replace_team"),
    path("dinners/<int:pk>/my-dinner/", MyDinnerView.as_view(), name="my_dinner"),
    path("matching/evaluation/", EvaluationView.as_view(), name="evaluation"),
]
