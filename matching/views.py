from django.contrib import messages
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from dinners.models import Dinner
from dinners.permissions import can_manage_dinner

from . import evaluation
from .evening import build_evening, map_markers, my_team
from .models import EvaluationRun, Stop
from .rules import COURSES, team_count_problem
from .services import (
    PlanError,
    draft_plan,
    make_plan,
    matched_teams,
    next_replacement,
    publish_plan,
    published_plan,
    replace_team,
    team_name,
)


class PlanView(UserPassesTestMixin, View):
    """Matching page for a dinner (#17): make a draft, review it, publish it. Staff and the dinner's own organizer (#81)."""

    raise_exception = True  # anonymous visitors get 403 too, not a login redirect

    def test_func(self):
        dinner = Dinner.objects.filter(pk=self.kwargs["pk"]).first()
        if dinner is None:
            return self.request.user.is_staff  # staff then see a 404 for a dinner that doesn't exist
        return can_manage_dinner(self.request.user, dinner)

    def get(self, request, pk):
        dinner = get_object_or_404(Dinner, pk=pk)
        team_count = matched_teams(dinner).count()
        plan = published_plan(dinner) or draft_plan(dinner)
        context = {
            "dinner": dinner,
            "team_count": team_count,
            "count_problem": team_count_problem(team_count),
            "plan": plan,
            "courses": courses_for(plan) if plan else [],
        }
        if plan is not None and plan.is_published:
            # A team that drops out can still be replaced by the next waitlisted team (#23).
            replacement = next_replacement(dinner)
            context["replacement_name"] = team_name(replacement) if replacement else ""
            context["plan_teams"] = [
                {"pk": team.pk, "name": team_name(team)} for team in matched_teams(dinner).order_by("pk")
            ]
        return render(request, "matching/plan.html", context)

    def post(self, request, pk):
        dinner = get_object_or_404(Dinner, pk=pk)
        action = request.POST.get("action")
        try:
            if action == "make":
                make_plan(dinner)
                messages.success(request, "A new draft plan is ready. Check it, then publish it.")
            elif action == "publish":
                publish_plan(dinner, by=request.user)
                messages.success(request, "The plan is published. It can no longer be changed.")
            else:
                return HttpResponseBadRequest("Unknown action.")
        except PlanError as error:
            messages.error(request, str(error))
        return redirect("matching:plan", pk=dinner.pk)


class ReplaceTeamView(UserPassesTestMixin, View):
    """A matched team drops out after publishing: the next waitlisted team takes its place (#23).

    Staff and the dinner's own organizer (#81), like the plan page.
    """

    raise_exception = True

    def test_func(self):
        # Same people as the plan page: staff and the dinner's own organizer (#81).
        dinner = Dinner.objects.filter(pk=self.kwargs["pk"]).first()
        if dinner is None:
            return self.request.user.is_staff  # staff then see a 404 for a dinner that doesn't exist
        return can_manage_dinner(self.request.user, dinner)

    def post(self, request, pk):
        dinner = get_object_or_404(Dinner, pk=pk)
        try:
            dropped_id = int(request.POST.get("team", ""))
        except ValueError:
            return HttpResponseBadRequest("Unknown team.")
        try:
            dropped, replacement = replace_team(dinner, dropped_id)
        except PlanError as error:
            messages.error(request, str(error))
        else:
            messages.success(
                request,
                f"{team_name(replacement)} take over from {team_name(dropped)}: same courses, same tables. "
                f"{team_name(dropped)} are cancelled.",
            )
        return redirect("matching:plan", pk=dinner.pk)


class EvaluationView(UserPassesTestMixin, View):
    """Staff page for the matching evaluation set (#34): AI vs fallback on saved scenarios.

    Showing the page is free (the fallback is computed here). Each "Run with AI" click asks
    OpenRouter for one scenario's plan, so clicks are capped at evaluation.DAILY_AI_RUNS a day.
    """

    raise_exception = True

    def test_func(self):
        return self.request.user.is_staff

    def get(self, request):
        runs = list(EvaluationRun.objects.all())
        rows = [
            {
                "scenario": scenario,
                "team_count": len(scenario.teams),
                "fallback": evaluation.fallback_score(scenario),
                "summary": evaluation.summary(runs, scenario),
            }
            for scenario in evaluation.SCENARIOS
        ]
        return render(
            request,
            "matching/evaluation.html",
            {
                "rows": rows,
                "runs": runs[:50],
                "runs_left": evaluation.ai_runs_left_today(),
                "daily_limit": evaluation.DAILY_AI_RUNS,
                "model_name": evaluation.model_name(),
            },
        )

    def post(self, request):
        scenario = evaluation.SCENARIOS_BY_KEY.get(request.POST.get("scenario", ""))
        if scenario is None:
            return HttpResponseBadRequest("Unknown scenario.")
        if evaluation.ai_runs_left_today() <= 0:
            messages.error(
                request, f"Today's limit of {evaluation.DAILY_AI_RUNS} AI runs is reached. Try again tomorrow."
            )
            return redirect("matching:evaluation")
        run = evaluation.run_with_ai(scenario)
        if run.ai_valid:
            messages.success(
                request,
                f"{scenario.title}: the AI's plan is valid, {run.ai_km} km in total "
                f"(fallback {run.fallback_km} km).",
            )
        else:
            messages.error(request, f"{scenario.title}: no valid AI plan. {run.notes}")
        return redirect("matching:evaluation")


class MyDinnerView(LoginRequiredMixin, View):
    """A participant's evening (#18, contract 5.5): their stops, the timed address reveal and a map."""

    def get(self, request, pk):
        dinner = get_object_or_404(Dinner, pk=pk)
        team = my_team(request.user, dinner)
        if team is None:
            raise Http404  # not a member of a matched team: nothing about this dinner or other teams
        plan = published_plan(dinner)
        context = {
            "dinner": dinner,
            "team": team,
            "plan": plan,
            "reveal_minutes": settings.ADDRESS_REVEAL_MINUTES,
        }
        if plan is not None:
            evening = build_evening(team, plan)
            if evening is None:
                raise Http404
            context["evening"] = evening
            context["markers"] = map_markers(dinner, evening)
            context["hosted"] = next((stop for stop in evening if stop["is_hosting"]), None)
        return render(request, "matching/my_dinner.html", context)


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
