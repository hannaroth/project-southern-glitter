from django.contrib import messages
from django.contrib.auth.mixins import UserPassesTestMixin
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from dinners.models import Dinner

from .models import Stop
from .rules import COURSES, team_count_problem
from .services import PlanError, draft_plan, make_plan, matched_teams, publish_plan, published_plan, team_name


class PlanView(UserPassesTestMixin, View):
    """Admin page for a dinner's matching (#17): make a draft, review it, publish it."""

    raise_exception = True  # anonymous visitors get 403 too, not a login redirect

    def test_func(self):
        return self.request.user.is_staff

    def get(self, request, pk):
        dinner = get_object_or_404(Dinner, pk=pk)
        team_count = matched_teams(dinner).count()
        plan = published_plan(dinner) or draft_plan(dinner)
        return render(
            request,
            "matching/plan.html",
            {
                "dinner": dinner,
                "team_count": team_count,
                "count_problem": team_count_problem(team_count),
                "plan": plan,
                "courses": courses_for(plan) if plan else [],
            },
        )

    def post(self, request, pk):
        dinner = get_object_or_404(Dinner, pk=pk)
        action = request.POST.get("action")
        try:
            if action == "make":
                make_plan(dinner)
                messages.success(request, "A new draft plan is ready. Check it, then publish it.")
            elif action == "publish":
                publish_plan(dinner)
                messages.success(request, "The plan is published. It can no longer be changed.")
            else:
                return HttpResponseBadRequest("Unknown action.")
        except PlanError as error:
            messages.error(request, str(error))
        return redirect("matching:plan", pk=dinner.pk)


def courses_for(plan):
    """The plan's tables grouped by course, with team names, for the template."""
    labels = dict(Stop.Course.choices)
    stops = plan.stops.select_related("host_team__creator", "host_team__partner").prefetch_related(
        "guest_teams__creator", "guest_teams__partner"
    )
    grouped = {course: [] for course in COURSES}
    for stop in stops:
        guests = sorted(stop.guest_teams.all(), key=lambda team: team.pk)
        grouped[stop.course].append(
            {"host": team_name(stop.host_team), "guests": [team_name(team) for team in guests]}
        )
    return [{"name": labels[course], "tables": grouped[course]} for course in COURSES]
