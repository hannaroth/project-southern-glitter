"""The admin's matching flow (#17): who is matched, make a draft, publish it."""

from django.db import transaction
from django.utils import timezone

from dinners.models import Dinner

from . import ai
from .models import MatchPlan, save_plan
from .rules import check_plan


ALREADY_PUBLISHED = "This dinner's plan is already published and can't be changed."


class PlanError(Exception):
    """A matching step the admin asked for can't be done; the message says why."""


def matched_teams(dinner):
    """The teams that take part in the matching: registered and with a partner, in id order.

    One definition, shared with the AI proposal (matching/ai.py); here with the members loaded for team names.
    """
    return ai.matched_teams(dinner).select_related("creator", "partner")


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

    The AI's plan if it is valid, otherwise the fixed rotation (#33, matching/ai.py).
    Raises ValueError if the teams can't be matched at all.
    """
    return ai.propose_plan(dinner)


def make_plan(dinner):
    """Propose a plan and store it as the dinner's draft, replacing the old draft only.

    Raises PlanError once a plan is published or when the teams can't be matched.
    The proposal can take up to 25 s with the AI, so it runs before the transaction
    and the dinner lock; the published check is repeated under the lock, and
    save_plan re-checks the teams.
    """
    if published_plan(dinner):
        raise PlanError(ALREADY_PUBLISHED)
    try:
        plan, source, notes = propose(dinner)
    except ValueError as error:
        raise PlanError(str(error)) from error
    with transaction.atomic():
        Dinner.objects.select_for_update().get(pk=dinner.pk)
        if published_plan(dinner):
            raise PlanError(ALREADY_PUBLISHED)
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
