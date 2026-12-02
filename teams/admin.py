from django.contrib import admin

from .geocode import geocode_team_after_commit
from .models import Team


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("dinner", "creator", "partner", "status", "created_at")
    list_filter = ("dinner", "status")
    search_fields = ("creator__email", "partner__email", "address")
    readonly_fields = ("invite_token", "created_at", "latitude", "longitude")

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # New coordinates when an admin adds a team or changes its address (#31).
        if not change or "address" in form.changed_data:
            geocode_team_after_commit(obj)
