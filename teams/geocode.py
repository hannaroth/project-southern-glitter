"""Addresses to coordinates through OpenStreetMap Nominatim (#31, contract 5.3 of docs/sprint-3-plan.md).

Free and without a key. Its usage policy asks for a real User-Agent, at most one request per
second and no bulk geocoding: we call it once per sign-up (and when an admin changes an
address), and `geocode_teams` pauses between requests. Any failure returns None, so a sign-up
never fails because of it.
"""

import json
import logging
import math
import urllib.parse
import urllib.request

from django.db import transaction

logger = logging.getLogger(__name__)

SEARCH_URL = "https://nominatim.openstreetmap.org/search"
TIMEOUT_SECONDS = 5
USER_AGENT = "yale-running-dinner/1.0 (+https://github.com/hannaroth/project-southern-glitter)"
DEFAULT_CITY = "New Haven, CT"


def build_query(address):
    """The search text: the address, plus ", New Haven, CT" when no city is given.

    A comma means the address already names a city or state ("12 Elm St, Hamden, CT"),
    so only a bare street address ("12 Elm St") gets New Haven added.
    """
    address = " ".join((address or "").split())
    if not address or "," in address:
        return address
    return f"{address}, {DEFAULT_CITY}"


def geocode(address):
    """(latitude, longitude) for an address, or None if it can't be found or anything fails."""
    query = build_query(address)
    if not query:
        return None
    params = urllib.parse.urlencode({"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "us"})
    request = urllib.request.Request(
        f"{SEARCH_URL}?{params}", headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            results = json.loads(response.read().decode("utf-8"))
        latitude, longitude = float(results[0]["lat"]), float(results[0]["lon"])
    except IndexError:
        logger.info("Geocoding: no result for an address")
        return None
    except Exception as exc:
        # Log the type only: the message could contain the address.
        logger.warning("Geocoding failed: %s", type(exc).__name__)
        return None
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    return latitude, longitude


def geocode_team(team):
    """Look up the team's address and store its coordinates (None for both if not found)."""
    coordinates = geocode(team.address)
    team.latitude, team.longitude = coordinates if coordinates else (None, None)
    type(team).objects.filter(pk=team.pk).update(latitude=team.latitude, longitude=team.longitude)
    return coordinates


def geocode_team_after_commit(team):
    """Geocode once the current transaction has committed, outside any row lock.

    Sign-up has already succeeded by then; the HTTP call can only add coordinates.
    """
    transaction.on_commit(lambda: geocode_team(team))
