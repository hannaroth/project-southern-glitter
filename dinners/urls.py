from django.urls import path

from .views import DinnerDetailView, EditDinnerView, NewDinnerView, OrganizeView, SignupsView, calendar_file

app_name = "dinners"

urlpatterns = [
    path("organize/", OrganizeView.as_view(), name="organize"),
    path("dinners/new/", NewDinnerView.as_view(), name="new"),
    path("dinners/<int:pk>/edit/", EditDinnerView.as_view(), name="edit"),
    path("dinners/<int:pk>/signups/", SignupsView.as_view(), name="signups"),
    path("dinners/<int:pk>/", DinnerDetailView.as_view(), name="detail"),
    path("dinners/<int:pk>/calendar.ics", calendar_file, name="calendar"),
]
