"""Who may run a dinner (#81). One shared check, also used by the waitlist replacement (#23)."""


def can_create_dinner(user):
    """Staff and organizers may create dinners; everyone else, including anonymous visitors, may not."""
    return bool(user.is_authenticated and user.is_active and (user.is_staff or user.is_organizer))


def can_manage_dinner(user, dinner):
    """May `user` edit `dinner`, see its sign-ups and make and publish its matching plan?

    Staff: every dinner. Organizer: only the dinners they organize, and only while they still
    have the organizer role (removing the role removes the access, whatever they created).
    Safe for anonymous users. Managing never includes seeing team addresses (teams.services.can_see_address).
    """
    if not user.is_authenticated or not user.is_active:
        return False
    if user.is_staff:
        return True
    return bool(user.is_organizer and dinner.organizer_id is not None and dinner.organizer_id == user.pk)
