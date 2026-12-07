"""The admin's matching flow (#17): who is matched, make a draft, publish it."""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from dinners.models import Dinner

from . import ai
from .models import MatchPlan, save_plan
from .rules import COURSES, check_plan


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


REVEAL_ALREADY_PASSED = (
    "You can't publish this plan: the addresses of the {course} hosts are already due to be shown "
    "to the teams. Move the dinner date and course times to the future first, then publish. "
    "(Our team can publish it for you if the dinner really is about to start.)"
)


def publish_plan(dinner, by=None):
    """Publish the dinner's draft; from then on the plan is read-only.

    `by` is the user publishing. A non-staff user (an organizer, #81) may not publish once any
    course's address reveal time has passed: they could otherwise backdate the dinner, read the
    host addresses on My Dinner and change it back. Checked on the freshly read, locked row, so
    it can't race an edit. `by=None` (the seed command) and staff are not restricted.
    """
    from .evening import reveal_time

    with transaction.atomic():
        dinner = Dinner.objects.select_for_update().get(pk=dinner.pk)
        if by is not None and not by.is_staff:
            now = timezone.now()
            for course in COURSES:
                if reveal_time(dinner, course) <= now:
                    raise PlanError(REVEAL_ALREADY_PASSED.format(course=course))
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


def next_replacement(dinner):
    """The waitlisted team that would take over from a dropout: the first complete one in sign-up order (#23)."""
    from teams.models import Team

    return (
        Team.objects.filter(dinner=dinner, status=Team.Status.WAITLISTED, partner__isnull=False)
        .select_related("creator", "partner")
        .order_by("created_at", "id")
        .first()
    )


def replace_team(dinner, dropped_id):
    """A matched team drops out after the plan is published; the next waitlisted team takes its place (#23).

    The replacement takes over every stop of the dropped team: the course it hosted and the two
    tables it was a guest at, so nobody else's evening changes. The dropped team is cancelled and
    the replacement registered. Returns (dropped, replacement); raises PlanError if it can't be done.
    """
    from teams.models import Team

    with transaction.atomic():
        # Same dinner lock as sign-up, cancel and publish, so two replacements can't race.
        dinner = Dinner.objects.select_for_update().get(pk=dinner.pk)
        plan = published_plan(dinner)
        if plan is None:
            raise PlanError("Teams can only be replaced in a published plan. Before that, make a new plan instead.")
        if dinner.date < timezone.localdate():
            raise PlanError("This dinner is over, so its teams can't be replaced any more.")
        dropped = (
            Team.objects.select_related("creator", "partner")
            .filter(pk=dropped_id, dinner=dinner, status=Team.Status.REGISTERED)
            .first()
        )
        if dropped is None or not plan.stops.filter(Q(host_team=dropped) | Q(guest_teams=dropped)).exists():
            raise PlanError("That team isn't part of this dinner's published plan.")
        replacement = next_replacement(dinner)
        if replacement is None:
            raise PlanError("No waitlisted team with a partner is left, so this team can't be replaced.")

        before = plan.as_plan()
        team_ids = {host for tables in before.values() for host, _ in tables} - {dropped.pk} | {replacement.pk}

        plan.stops.filter(host_team=dropped).update(host_team=replacement)
        for stop in plan.stops.filter(guest_teams=dropped):
            stop.guest_teams.remove(dropped)
            stop.guest_teams.add(replacement)
        dropped.status = Team.Status.CANCELLED
        dropped.cancelled_at = timezone.now()
        dropped.save(update_fields=["status", "cancelled_at"])
        replacement.status = Team.Status.REGISTERED
        replacement.save(update_fields=["status"])

        # The swap must leave a valid plan; if it doesn't, nothing above is kept.
        if check_plan(sorted(team_ids), plan.as_plan()):
            raise PlanError("Replacing this team would break the plan, so nothing was changed.")
        note = f"{timezone.localdate():%b} {timezone.localdate().day}: team {replacement.pk} replaced team {dropped.pk}."
        plan.notes = f"{plan.notes} {note}".strip()
        plan.save(update_fields=["notes"])
    return dropped, replacement
