from django.db.models import Q
from django.utils import timezone

from .models import Team


def current_team(request):
    """The signed-in user's next upcoming, not-cancelled team, for the "My team" link in the header."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {"current_team": None}
    team = (
        Team.objects.filter(Q(creator=user) | Q(partner=user))
        .exclude(status=Team.Status.CANCELLED)
        .filter(dinner__date__gte=timezone.localdate())
        .select_related("dinner")
        .order_by("dinner__date", "created_at")
        .first()
    )
    return {"current_team": team}
