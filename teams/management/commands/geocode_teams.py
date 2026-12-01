"""Fill in missing coordinates for teams (#31). Safe to run twice: teams with coordinates are skipped."""

import time

from django.core.management.base import BaseCommand

from teams.geocode import geocode_team
from teams.models import Team

PAUSE_SECONDS = 1.1  # Nominatim's usage policy: at most one request per second; patched in tests


class Command(BaseCommand):
    help = "Look up coordinates for every team that has an address but no coordinates yet."

    def handle(self, *args, **options):
        teams = Team.objects.filter(latitude__isnull=True).exclude(address="").order_by("pk")
        found = missed = 0
        for index, team in enumerate(teams):
            if index and PAUSE_SECONDS:
                time.sleep(PAUSE_SECONDS)
            if geocode_team(team):
                found += 1
            else:
                missed += 1
        self.stdout.write(f"Geocoded {found} team(s); {missed} address(es) not found.")
