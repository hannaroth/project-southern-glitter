from django.contrib import admin
from django.db import transaction

from teams.services import promote_after_cap_change

from .models import Dinner


@admin.register(Dinner)
class DinnerAdmin(admin.ModelAdmin):
    list_display = ("title", "date", "theme", "team_cap", "signup_deadline")
    ordering = ("date",)
    fieldsets = (
        ("Basics", {"fields": ("title", "theme", "date")}),
        ("Course times", {"fields": ("starter_time", "main_time", "dessert_time")}),
        ("After-party", {"fields": ("after_party_name", "after_party_address", "after_party_latitude", "after_party_longitude")}),
        ("Sign-ups", {"fields": ("team_cap", "signup_deadline"), "description": "Leave the team cap empty for no limit; then nobody is waitlisted."}),
    )

    def save_model(self, request, obj, form, change):
        # A raised or cleared team cap lets waitlisted teams move up (#81).
        with transaction.atomic():
            super().save_model(request, obj, form, change)
            if change and "team_cap" in form.changed_data:
                promote_after_cap_change(obj)
