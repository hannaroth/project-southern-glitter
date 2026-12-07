from django import forms

from .models import Dinner


class DinnerForm(forms.ModelForm):
    """The "New dinner" and "Edit dinner" form (#81).

    The organizer is never a field: the creator becomes the organizer in the view, so a POST
    can't name anyone else. The model's clean() checks the course order and the deadline.
    """

    team_cap = forms.IntegerField(
        label="Team cap",
        min_value=1,
        required=False,
        help_text="The most teams of two that can take part. Leave empty for no limit; then nobody is waitlisted.",
    )

    class Meta:
        model = Dinner
        fields = (
            "title",
            "theme",
            "date",
            "starter_time",
            "main_time",
            "dessert_time",
            "after_party_name",
            "after_party_address",
            "signup_deadline",
            "team_cap",
        )
        labels = {
            "title": "Title",
            "theme": "Theme",
            "date": "Date",
            "starter_time": "Starter starts at",
            "main_time": "Main course starts at",
            "dessert_time": "Dessert starts at",
            "after_party_name": "After-party name",
            "after_party_address": "After-party address",
            "signup_deadline": "Sign-up deadline",
        }
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "starter_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "main_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "dessert_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "signup_deadline": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        }
