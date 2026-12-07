from django.contrib import messages
from django.contrib.auth.mixins import UserPassesTestMixin
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.decorators.http import require_GET
from django.views.generic import DetailView, ListView

from matching.models import MatchPlan
from matching.services import published_plan, team_name
from teams.models import Team
from teams.services import active_team_for, promote_after_cap_change

from .forms import DinnerForm
from .ics import build_ics
from .models import Dinner
from .permissions import can_create_dinner, can_manage_dinner


class HomeView(ListView):
    """Home page: dinners dated today or later (project time zone), soonest first."""

    model = Dinner
    template_name = "home.html"
    context_object_name = "dinners"

    def get_queryset(self):
        return Dinner.objects.filter(date__gte=timezone.localdate())


class DinnerDetailView(DetailView):
    """A dinner's public page, made to be shared (#14).

    Anyone can open it, logged in or not, so it shows only public details:
    no team addresses and no after-party address (those come with #18).
    """

    model = Dinner
    template_name = "dinners/detail.html"
    context_object_name = "dinner"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        dinner = self.object
        path = reverse("dinners:detail", args=[dinner.pk])
        context.update(
            share_url=self.request.build_absolute_uri(path),
            login_url=f"{reverse('login')}?next={path}",
            is_past=dinner.date < timezone.localdate(),
            signups_closed=timezone.now() >= dinner.signup_deadline,
            my_team=active_team_for(self.request.user, dinner),
            can_manage=can_manage_dinner(self.request.user, dinner),
        )
        return context


@require_GET
def calendar_file(request, pk):
    """Download the dinner as an .ics file (#22). Public: it holds only what the dinner page shows."""
    dinner = get_object_or_404(Dinner, pk=pk)
    response = HttpResponse(build_ics(dinner), content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="running-dinner-{dinner.pk}.ics"'
    return response
class CanCreateMixin(UserPassesTestMixin):
    """Staff and organizers only; everyone else, anonymous visitors included, gets 403."""

    raise_exception = True

    def test_func(self):
        return can_create_dinner(self.request.user)


class CanManageMixin(UserPassesTestMixin):
    """Staff, or the dinner's own organizer; everyone else gets 403, on GET and on POST."""

    raise_exception = True

    def test_func(self):
        dinner = Dinner.objects.filter(pk=self.kwargs["pk"]).first()
        if dinner is None:
            return self.request.user.is_staff  # staff then see a 404 for a dinner that doesn't exist
        return can_manage_dinner(self.request.user, dinner)


class OrganizeView(CanCreateMixin, View):
    """The organizer's start page: their dinners (all of them for staff) and the "New dinner" button."""

    def get(self, request):
        dinners = Dinner.objects.all() if request.user.is_staff else Dinner.objects.filter(organizer=request.user)
        return render(request, "dinners/organize.html", {"dinners": dinners.order_by("-date", "title")})


class NewDinnerView(CanCreateMixin, View):
    def get(self, request):
        return render(request, "dinners/form.html", {"form": DinnerForm(), "dinner": None})

    def post(self, request):
        form = DinnerForm(request.POST)
        if not form.is_valid():
            return render(request, "dinners/form.html", {"form": form, "dinner": None})
        dinner = form.save(commit=False)
        dinner.organizer = request.user  # always the creator, never taken from the POST
        dinner.save()
        messages.success(request, "Your dinner is created. Share its page so teams can sign up.")
        return redirect("dinners:detail", pk=dinner.pk)


class EditDinnerView(CanManageMixin, View):
    def get(self, request, pk):
        dinner = get_object_or_404(Dinner, pk=pk)
        locked = not request.user.is_staff and published_plan(dinner) is not None
        form = DinnerForm(instance=dinner, schedule_locked=locked)
        return render(request, "dinners/form.html", {"form": form, "dinner": dinner})

    def post(self, request, pk):
        get_object_or_404(Dinner, pk=pk)
        with transaction.atomic():
            # Same lock as sign-up and cancel, so a cap change and a sign-up can't race for a spot.
            dinner = Dinner.objects.select_for_update().get(pk=pk)
            locked = not request.user.is_staff and published_plan(dinner) is not None
            # the organizer is not a field: never changed here
            form = DinnerForm(request.POST, instance=dinner, schedule_locked=locked)
            if not form.is_valid():
                return render(request, "dinners/form.html", {"form": form, "dinner": dinner})
            form.save()
            promoted = promote_after_cap_change(dinner) if "team_cap" in form.changed_data else []
        messages.success(request, "The dinner is saved.")
        if promoted:
            count = len(promoted)
            messages.info(request, f"{count} waitlisted team{'s' if count > 1 else ''} moved up into the new free spots.")
        return redirect("dinners:detail", pk=pk)


class SignupsView(CanManageMixin, View):
    """Who signed up, for running the dinner (#81): team names, status, waitlist place and diets.

    Deliberately no home addresses, coordinates or invite links, and no emails: being an organizer
    doesn't widen who may see an address (teams.services.can_see_address stays members and staff).
    """

    def get(self, request, pk):
        dinner = get_object_or_404(Dinner, pk=pk)
        teams = Team.objects.filter(dinner=dinner).select_related("creator", "partner")
        rows = {Team.Status.REGISTERED: [], Team.Status.WAITLISTED: [], Team.Status.CANCELLED: []}
        for team in teams:  # sign-up order
            rows[team.status].append(
                {
                    "name": team_name(team),
                    "complete": team.is_complete,
                    "diets": team.dietary_labels(),
                    "notes": team.dietary_notes,
                    "course": team.get_preferred_course_display(),
                }
            )
        for position, row in enumerate(rows[Team.Status.WAITLISTED], start=1):
            row["position"] = position
        return render(
            request,
            "dinners/signups.html",
            {
                "dinner": dinner,
                "registered": rows[Team.Status.REGISTERED],
                "waitlisted": rows[Team.Status.WAITLISTED],
                "cancelled": rows[Team.Status.CANCELLED],
                "complete_count": sum(row["complete"] for row in rows[Team.Status.REGISTERED]),
                "plan_published": MatchPlan.objects.filter(dinner=dinner, status=MatchPlan.Status.PUBLISHED).exists(),
            },
        )
