from django.contrib import admin

from .models import EvaluationRun, MatchPlan, Stop


class StopInline(admin.TabularInline):
    model = Stop
    extra = 0
    fields = ("course", "host_team", "guest_teams")
    readonly_fields = fields
    can_delete = False


@admin.register(MatchPlan)
class MatchPlanAdmin(admin.ModelAdmin):
    """Read-only view; plans are made and published on the dinner's plan page."""

    list_display = ("dinner", "status", "source", "created_at", "published_at")
    list_filter = ("status", "source", "dinner")
    readonly_fields = ("dinner", "status", "source", "notes", "created_at", "published_at")
    inlines = [StopInline]

    def has_add_permission(self, request):
        return False


@admin.register(EvaluationRun)
class EvaluationRunAdmin(admin.ModelAdmin):
    """Read-only; runs are made on the evaluation page (#34). Deleting a test run is allowed."""

    list_display = ("created_at", "scenario", "model_name", "source", "ai_km", "fallback_km")
    list_filter = ("scenario", "model_name", "source")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
