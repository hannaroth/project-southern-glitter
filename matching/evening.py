"""One team's evening for the My Dinner page (#18, contract 5.5): stops, timed address reveal, map data."""

from datetime import datetime, timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from teams.models import Team

from .models import Stop
from .rules import COURSES
from .services import team_name

COURSE_TIME_FIELDS = {"starter": "starter_time", "main": "main_time", "dessert": "dessert_time"}


def course_start(dinner, course):
    """When `course` starts, as an aware datetime in the project time zone."""
    return timezone.make_aware(datetime.combine(dinner.date, getattr(dinner, COURSE_TIME_FIELDS[course])))


def reveal_time(dinner, course):
    """From this moment the address of the table hosting `course` is shown to the teams eating there."""
    return course_start(dinner, course) - timedelta(minutes=settings.ADDRESS_REVEAL_MINUTES)


def my_team(user, dinner):
    """The user's matched team (registered, with a partner) for the dinner, or None."""
    return (
        Team.objects.filter(dinner=dinner, status=Team.Status.REGISTERED, partner__isnull=False)
        .filter(Q(creator=user) | Q(partner=user))
        .select_related("creator", "partner")
        .first()
    )


def _guests(stop):
    return sorted(stop.guest_teams.all(), key=lambda team: team.pk)


def build_evening(team, plan, now=None):
    """The team's stops in course order, or None if the plan has no stop for the team.

    Each stop has: course, label, start, host name, `is_hosting`, `revealed`, `reveal_at`, the address
    only when revealed (our own address always), and for the table we host the guests' diets.
    """
    now = now or timezone.now()
    dinner = plan.dinner
    stops = (
        Stop.objects.filter(plan=plan)
        .filter(Q(host_team=team) | Q(guest_teams=team))
        .distinct()
        .select_related("host_team__creator", "host_team__partner")
        .prefetch_related("guest_teams__creator", "guest_teams__partner")
    )
    by_course = {stop.course: stop for stop in stops}
    if not by_course:
        return None
    labels = dict(Stop.Course.choices)
    result = []
    for course in COURSES:
        stop = by_course.get(course)
        if stop is None:
            continue
        hosting = stop.host_team_id == team.pk
        reveal_at = reveal_time(dinner, course)
        revealed = hosting or now >= reveal_at
        host = stop.host_team
        entry = {
            "course": course,
            "label": labels[course],
            "start": course_start(dinner, course),
            "host_name": team_name(host),
            "is_hosting": hosting,
            "revealed": revealed,
            "reveal_at": reveal_at,
            "address": host.address if revealed else "",
            "latitude": host.latitude if revealed else None,
            "longitude": host.longitude if revealed else None,
            "guests": [],
        }
        if hosting:
            entry["guests"] = [
                {
                    "name": team_name(guest),
                    "diets": guest.dietary_labels(),
                    "notes": guest.dietary_notes,
                }
                for guest in _guests(stop)
            ]
        result.append(entry)
    return result


def map_markers(dinner, evening):
    """Markers for the map: only revealed stops that have coordinates, plus the after-party.

    Unrevealed stops are left out completely, so neither their address nor their coordinates
    reach the page.
    """
    markers = []
    for stop in evening:
        if stop["revealed"] and stop["latitude"] is not None and stop["longitude"] is not None:
            title = stop["label"] + (" (we host)" if stop["is_hosting"] else "")
            markers.append(
                {"lat": stop["latitude"], "lng": stop["longitude"], "title": title, "detail": stop["address"]}
            )
    if dinner.after_party_latitude is not None and dinner.after_party_longitude is not None:
        markers.append(
            {
                "lat": dinner.after_party_latitude,
                "lng": dinner.after_party_longitude,
                "title": "After-party: " + dinner.after_party_name,
                "detail": dinner.after_party_address,
            }
        )
    return markers
