"""The admin's matching flow (#17): who is matched, make a draft, publish it."""

from django.db import transaction
from django.utils import timezone

from dinners.models import Dinner
from teams.models import Team

from .models import MatchPlan, save_plan
from .rules import check_plan, fallback_plan

FALLBACK_NOTE = "The AI proposal isn't available yet, so the fixed rotation was used."


class PlanError(Exception):
    """A matching step the admin asked for can't be done; the message says why."""


def matched_teams(dinner):
    """The teams that take part in the matching: registered and with a partner."""
    return Team.objects.filter(
        dinner=dinner, status=Team.Status.REGISTERED, partner__isnull=False
    ).select_related("creator", "partner")


def team_name(team):
    """A short name for a team made of its members' first names."""
    if team.partner_id is None:
        return team.creator.display_name
    return f"{team.creator.display_name} & {team.partner.display_name}"


def published_plan(dinner):
    return MatchPlan.objects.filter(dinner=dinner, status=MatchPlan.Status.PUBLISHED).first()


def draft_plan(dinner):
    return MatchPlan.objects.filter(dinner=dinner, status=MatchPlan.Status.DRAFT).first()


def propose(dinner):
    """The one place a plan is proposed: (plan, source, notes).

    Uses the fixed rotation for now. #33 swaps in `propose_plan(dinner)` from
    matching/ai.py, which returns the same triple.
    """
    teams = list(matched_teams(dinner))
    preferences = {team.pk: team.preferred_course for team in teams}
    plan = fallback_plan([team.pk for team in teams], preferences)
    return plan, MatchPlan.Source.FALLBACK, FALLBACK_NOTE


def make_plan(dinner):
    """Propose a plan and store it as the dinner's draft, replacing the old draft only.

    Raises PlanError once a plan is published or when the teams can't be matched.
    """
    with transaction.atomic():
        Dinner.objects.select_for_update().get(pk=dinner.pk)
        if published_plan(dinner):
            raise PlanError("This dinner's plan is already published and can't be changed.")
        try:
            plan, source, notes = propose(dinner)
        except ValueError as error:
            raise PlanError(str(error)) from error
        MatchPlan.objects.filter(dinner=dinner, status=MatchPlan.Status.DRAFT).delete()
        try:
            return save_plan(dinner, plan, source, notes)
        except ValueError as error:
            raise PlanError(str(error)) from error


def publish_plan(dinner):
    """Publish the dinner's draft; from then on the plan is read-only."""
    with transaction.atomic():
        Dinner.objects.select_for_update().get(pk=dinner.pk)
        if published_plan(dinner):
            raise PlanError("This dinner's plan is already published.")
        draft = draft_plan(dinner)
        if draft is None:
            raise PlanError("There is no draft plan to publish. Make a plan first.")
        team_ids = list(matched_teams(dinner).values_list("pk", flat=True))
        if check_plan(team_ids, draft.as_plan()):
            raise PlanError("The teams have changed since this draft was made. Make a new plan.")
        draft.status = MatchPlan.Status.PUBLISHED
        draft.published_at = timezone.now()
        draft.save(update_fields=["status", "published_at"])
        return draft
