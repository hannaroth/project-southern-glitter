"""Business rules for teams (docs/sprint-2-plan.md, section 5.3)."""

from django.db.models import Q
from django.utils import timezone

from dinners.models import Dinner

from .models import Team


def signups_open(dinner):
    """Sign-ups, invite accepts and cancels are allowed until the dinner's deadline."""
    return timezone.now() < dinner.signup_deadline


def active_team_for(user, dinner):
    """The user's non-cancelled team for this dinner (as creator or partner), or None."""
    if not user.is_authenticated:
        return None
    return (
        Team.objects.filter(dinner=dinner)
        .exclude(status=Team.Status.CANCELLED)
        .filter(Q(creator=user) | Q(partner=user))
        .first()
    )


def can_see_address(user, team):
    """A team's address is visible only to its two members and admins."""
    return user.is_authenticated and (user.is_staff or team.is_member(user))


def registered_count(dinner, *, exclude=None):
    """Non-cancelled teams holding one of the dinner's `team_cap` spots."""
    teams = Team.objects.filter(dinner=dinner, status=Team.Status.REGISTERED)
    if exclude is not None and exclude.pk is not None:
        teams = teams.exclude(pk=exclude.pk)
    return teams.count()


def is_full(dinner):
    """True once every spot is taken, so the next team goes on the waitlist (never without a cap)."""
    if dinner.team_cap is None:
        return False
    return registered_count(dinner) >= dinner.team_cap


def assign_status(team):
    """Waitlist (#28): set and return the status of a team being created.

    REGISTERED while fewer than `team_cap` teams hold a spot, otherwise WAITLISTED.
    A dinner without a cap (`team_cap` is None) has no limit, so nobody is waitlisted.
    A team holds its spot from sign-up, before its partner accepts (decided Nov 15).
    Call it inside the sign-up transaction that locks the dinner row, so two
    sign-ups can't both take the last spot.
    """
    cap = team.dinner.team_cap
    if cap is None or registered_count(team.dinner, exclude=team) < cap:
        team.status = Team.Status.REGISTERED
    else:
        team.status = Team.Status.WAITLISTED
    return team.status


def waitlist_position(team):
    """1-based place on the dinner's waitlist in sign-up order, or None if not waitlisted."""
    if team.status != Team.Status.WAITLISTED:
        return None
    ahead = Team.objects.filter(dinner_id=team.dinner_id, status=Team.Status.WAITLISTED).filter(
        Q(created_at__lt=team.created_at) | Q(created_at=team.created_at, id__lt=team.id)
    )
    return ahead.count() + 1


def accept_refusal(user, team):
    """Why `user` may not accept `team`'s partner invite, or None if they may."""
    if team.status == Team.Status.CANCELLED:
        return "This team has cancelled its sign-up."
    if user.pk == team.creator_id:
        return "This is your own team's invite link. Send it to your partner instead."
    if team.partner_id is not None:
        return "This team already has a partner."
    if not signups_open(team.dinner):
        return "Sign-ups for this dinner are closed."
    if active_team_for(user, team.dinner):
        return "You already have a team for this dinner, so you can't join another one."
    return None


def promote_waitlist(dinner):
    """Move waitlisted teams up, in sign-up order, while the dinner has free spots (#15).

    Returns the teams that became REGISTERED. Call it inside a transaction that
    has locked the dinner row, like sign-up and cancel do.
    """
    promoted = []
    waiting = Team.objects.filter(dinner=dinner, status=Team.Status.WAITLISTED).order_by("created_at", "id")
    if dinner.team_cap is not None:
        free = dinner.team_cap - registered_count(dinner)
        if free <= 0:
            return promoted
        waiting = waiting[:free]
    # Without a cap there is no limit, so every waitlisted team moves up.
    for team in waiting:
        team.status = Team.Status.REGISTERED
        team.save(update_fields=["status"])
        promoted.append(team)
    return promoted


def promote_after_cap_change(dinner):
    """The cap was raised or cleared: move waitlisted teams up into the new free spots (#81).

    Lowering a cap never removes anyone: teams that are registered stay registered, and the
    new cap only decides who gets in from now on. Once the plan is published the set of
    teams is final (replacing a dropout is #23), so nothing moves then. Call it inside a
    transaction; it locks the dinner row like sign-up and cancel do. Returns the promoted teams.
    """
    from matching.models import MatchPlan

    dinner = Dinner.objects.select_for_update().get(pk=dinner.pk)
    if MatchPlan.objects.filter(dinner=dinner, status=MatchPlan.Status.PUBLISHED).exists():
        return []
    return promote_waitlist(dinner)


def cancel_refusal(user, team):
    """Why `user` may not cancel `team`, or None if they may (#15)."""
    if not team.is_member(user):
        return "Only the two members of a team can cancel it."
    if team.status == Team.Status.CANCELLED:
        return "This team has already cancelled."
    if not signups_open(team.dinner):
        return "Sign-ups for this dinner are closed, so the team can no longer cancel here. Please contact the organizers."
    return None


def vibe_refusal(user, team):
    """Why `user` may not change `team`'s vibe, or None if they may (#82)."""
    if not team.is_member(user):
        return "Only the two members of a team can change its vibe."
    if team.status == Team.Status.CANCELLED:
        return "This team has cancelled its sign-up."
    if not signups_open(team.dinner):
        return "Sign-ups for this dinner are closed, so the vibe can no longer be changed."
    return None
