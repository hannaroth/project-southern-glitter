from datetime import datetime, time

from django import forms
from django.utils import timezone

from .models import Dinner


def _minute(value):
    """Drop seconds and microseconds: the form widgets only carry hours and minutes."""
    if isinstance(value, datetime):
        return timezone.localtime(value).replace(second=0, microsecond=0)
    if isinstance(value, time):
        return value.replace(second=0, microsecond=0)
    return value


class DinnerForm(forms.ModelForm):
    """The "New dinner" and "Edit dinner" form (#81).

    The organizer is never a field: the creator becomes the organizer in the view, so a POST
    can't name anyone else. The model's clean() checks the course order and the deadline.
    """

    SCHEDULE_FIELDS = ("date", "starter_time", "main_time", "dessert_time", "signup_deadline")
    SCHEDULE_LOCKED = (
        "The date, course times and sign-up deadline can't be changed any more: the matching plan is "
        "published and teams see their host addresses a set time before each course. Our team can "
        "change it for you if you really need to."
    )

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

    def __init__(self, *args, schedule_locked=False, **kwargs):
        super().__init__(*args, **kwargs)
        # Once the plan is published, a non-staff organizer may not move the dinner in time (the
        # address reveal is computed from it). Snapshot the saved values before validation changes the instance.
        self.schedule_locked = schedule_locked and self.instance.pk is not None
        self._saved_raw = {name: getattr(self.instance, name) for name in self.SCHEDULE_FIELDS}

    def clean(self):
        cleaned = super().clean()
        if self.schedule_locked:
            for name in self.SCHEDULE_FIELDS:
                if name not in cleaned:
                    continue
                if _minute(cleaned[name]) != _minute(self._saved_raw[name]):
                    self.add_error(name, self.SCHEDULE_LOCKED)
                else:
                    cleaned[name] = self._saved_raw[name]  # keep the exact stored value (seconds the widget dropped)
        return cleaned

    def save(self, commit=True):
        # A new after-party address makes the stored map position stale: clear it (#18 shows no marker without one).
        if self.instance.pk is not None and "after_party_address" in self.changed_data:
            self.instance.after_party_latitude = None
            self.instance.after_party_longitude = None
        return super().save(commit=commit)
