"""The My Dinner page (#18, contract 5.5): stops, timed address reveal, map markers, who may look."""

import json
import re
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from matching.evening import course_start
from matching.models import MatchPlan, Stop, save_plan
from matching.rules import fallback_plan
from matching.services import matched_teams, publish_plan
from matching.tests.test_plan import make_team, make_teams
from teams.models import Team
from teams.tests.helpers import make_dinner, make_user

NOW = "django.utils.timezone.now"


def published_dinner(**kw):
    """A dinner with 9 complete teams that have coordinates and a published fallback plan."""
    dinner = make_dinner(**kw)
    teams = make_teams(dinner, 9)
    for number, team in enumerate(teams):
        team.latitude = 41.30 + number / 100
        team.longitude = -72.92 - number / 100
        team.address = f"{number + 1} Secret Lane"
        team.save()
    dinner.after_party_latitude = 41.3083
    dinner.after_party_longitude = -72.9279
    dinner.save()
    ids = list(matched_teams(dinner).values_list("pk", flat=True))
    save_plan(dinner, fallback_plan(ids), MatchPlan.Source.FALLBACK)
    publish_plan(dinner)
    return dinner, teams


def url(dinner):
    return reverse("matching:my_dinner", args=[dinner.pk])


def markers_of(response):
    match = re.search(r'<script id="map-markers" type="application/json">(.*?)</script>', response.content.decode())
    return json.loads(match.group(1)) if match else []


class Setup(TestCase):
    def setUp(self):
        self.dinner, self.teams = published_dinner()
        self.team = self.teams[0]
        self.client.force_login(self.team.creator)
        self.hosted = Stop.objects.get(plan__dinner=self.dinner, host_team=self.team)
        self.other_stops = Stop.objects.filter(plan__dinner=self.dinner, guest_teams=self.team)

    def host_of(self, course):
        return self.other_stops.get(course=course).host_team

    def at(self, course, minutes_before):
        return patch(NOW, return_value=course_start(self.dinner, course) - timedelta(minutes=minutes_before))


class AccessTests(Setup):
    def test_login_required(self):
        self.client.logout()
        response = self.client.get(url(self.dinner))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_both_partners_see_the_page(self):
        self.client.force_login(self.team.partner)
        self.assertEqual(self.client.get(url(self.dinner)).status_code, 200)

    def test_non_member_gets_404_and_nothing_about_other_teams(self):
        stranger = make_user("stranger@example.com")
        self.client.force_login(stranger)
        response = self.client.get(url(self.dinner))
        self.assertEqual(response.status_code, 404)
        self.assertNotContains(response, "Secret Lane", status_code=404)

    def test_staff_who_is_not_a_member_gets_404(self):
        self.client.force_login(make_user("boss@example.com", is_staff=True))
        self.assertEqual(self.client.get(url(self.dinner)).status_code, 404)

    def test_member_of_another_dinner_gets_404(self):
        other = make_dinner(title="Other Feast")
        team = make_team(other)
        self.client.force_login(team.creator)
        self.assertEqual(self.client.get(url(self.dinner)).status_code, 404)

    def test_waitlisted_and_cancelled_teams_get_404(self):
        for status in (Team.Status.WAITLISTED, Team.Status.CANCELLED):
            team = make_team(self.dinner, status=status)
            self.client.force_login(team.creator)
            self.assertEqual(self.client.get(url(self.dinner)).status_code, 404)

    def test_unknown_dinner_gets_404(self):
        self.assertEqual(self.client.get(reverse("matching:my_dinner", args=[99999])).status_code, 404)


class NotPublishedTests(TestCase):
    def test_friendly_state_before_the_plan_is_published(self):
        dinner = make_dinner()
        team = make_teams(dinner, 9)[0]
        ids = list(matched_teams(dinner).values_list("pk", flat=True))
        save_plan(dinner, fallback_plan(ids), MatchPlan.Source.FALLBACK)  # a draft only
        self.client.force_login(team.creator)
        response = self.client.get(url(dinner))
        self.assertContains(response, "The plan isn't out yet")
        self.assertNotContains(response, "Our evening")
        self.assertNotContains(response, "leaflet")
        self.assertNotContains(response, "Secret Lane")


class ContentTests(Setup):
    def test_shows_course_we_host_and_guest_diets(self):
        guests = list(self.hosted.guest_teams.order_by("pk"))
        guests[0].dietary_restrictions = ["vegan", "nut_allergy"]
        guests[0].dietary_notes = "no shellfish"
        guests[0].save()
        response = self.client.get(url(self.dinner))
        self.assertContains(response, f"We host the {self.hosted.get_course_display().lower()}")
        self.assertContains(response, "Vegan, Nut allergy")
        self.assertContains(response, "no shellfish")
        self.assertContains(response, "no dietary restrictions")  # the other guest team

    def test_does_not_show_dietary_needs_of_teams_we_only_eat_with(self):
        host = self.host_of("starter" if self.hosted.course != "starter" else "main")
        host.dietary_restrictions = ["vegan"]
        host.save()
        self.assertNotContains(self.client.get(url(self.dinner)), "Vegan")

    def test_three_stops_in_course_order_and_the_after_party(self):
        response = self.client.get(url(self.dinner))
        html = response.content.decode()
        self.assertEqual(len(response.context["evening"]), 3)
        positions = [html.index("· " + label) for label in ("Starter", "Main", "Dessert")]
        self.assertEqual(positions, sorted(positions))
        self.assertContains(response, "After-party")
        self.assertContains(response, self.dinner.after_party_name)
        self.assertContains(response, "6:00 PM")
        self.assertContains(response, "9:00 PM")

    def test_own_address_is_always_shown(self):
        with self.at(self.hosted.course, minutes_before=24 * 60):
            response = self.client.get(url(self.dinner))
        self.assertContains(response, self.team.address)

    def test_link_from_the_team_page_only_once_published(self):
        response = self.client.get(reverse("teams:detail", args=[self.team.pk]))
        self.assertContains(response, url(self.dinner))
        MatchPlan.objects.all().update(status="draft", published_at=None)
        response = self.client.get(reverse("teams:detail", args=[self.team.pk]))
        self.assertNotContains(response, url(self.dinner))


class AddressRevealTests(Setup):
    def eaten_course(self):
        return next(c for c in ("starter", "main", "dessert") if c != self.hosted.course)

    def test_hidden_more_than_30_minutes_before_the_course(self):
        course = self.eaten_course()
        host = self.host_of(course)
        with self.at(course, minutes_before=31):
            response = self.client.get(url(self.dinner))
        self.assertNotContains(response, host.address)
        self.assertContains(response, "Address revealed at")

    def test_shown_from_30_minutes_before_the_course(self):
        course = self.eaten_course()
        host = self.host_of(course)
        for minutes in (30, 5, -60):
            with self.subTest(minutes_before=minutes), self.at(course, minutes_before=minutes):
                self.assertContains(self.client.get(url(self.dinner)), host.address)

    def test_each_course_reveals_on_its_own_time(self):
        first, second = [c for c in ("starter", "main", "dessert") if c != self.hosted.course]
        with self.at(first, minutes_before=10):
            response = self.client.get(url(self.dinner))
        self.assertContains(response, self.host_of(first).address)
        later_host = self.host_of(second)
        self.assertNotContains(response, later_host.address)

    def test_reveal_time_is_shown_in_local_time(self):
        course = self.eaten_course()
        expected = {"starter": "5:30 PM", "main": "7:00 PM", "dessert": "8:30 PM"}[course]
        with self.at(course, minutes_before=120):
            self.assertContains(self.client.get(url(self.dinner)), f"Address revealed at {expected}")

    @override_settings(ADDRESS_REVEAL_MINUTES=60)
    def test_reveal_window_comes_from_the_setting(self):
        course = self.eaten_course()
        host = self.host_of(course)
        with self.at(course, minutes_before=45):
            self.assertContains(self.client.get(url(self.dinner)), host.address)
        with self.at(course, minutes_before=61):
            self.assertNotContains(self.client.get(url(self.dinner)), host.address)

    def test_only_teams_eating_there_see_it(self):
        """A team that is not at a table never gets its host's address, however late it is."""
        stop = self.other_stops.first()
        outsider = next(t for t in self.teams if t != stop.host_team and t != self.team and t not in stop.guest_teams.all())
        self.client.force_login(outsider.creator)
        with self.at(stop.course, minutes_before=-10):
            response = self.client.get(url(self.dinner))
        self.assertNotContains(response, stop.host_team.address)
        self.assertNotContains(response, f"{stop.host_team.latitude}")


class MapTests(Setup):
    def test_markers_hide_unrevealed_stops(self):
        with self.at("starter", minutes_before=24 * 60):
            response = self.client.get(url(self.dinner))
        titles = [m["title"] for m in markers_of(response)]
        self.assertIn("After-party: Some Bar", titles)
        self.assertIn(f"{self.hosted.get_course_display()} (we host)", titles)
        self.assertEqual(len(titles), 2)
        body = response.content.decode()
        for stop in self.other_stops:
            self.assertNotIn(stop.host_team.address, body)
            self.assertNotIn(str(stop.host_team.latitude), body)
            self.assertNotIn(str(stop.host_team.longitude), body)

    def test_revealed_stop_gets_a_marker(self):
        course = next(c for c in ("starter", "main", "dessert") if c != self.hosted.course)
        host = self.host_of(course)
        with self.at(course, minutes_before=15):
            markers = markers_of(self.client.get(url(self.dinner)))
        self.assertIn((host.latitude, host.longitude), [(m["lat"], m["lng"]) for m in markers])

    def test_revealed_stop_without_coordinates_has_no_marker_but_stays_listed(self):
        course = next(c for c in ("starter", "main", "dessert") if c != self.hosted.course)
        host = self.host_of(course)
        Team.objects.filter(pk=host.pk).update(latitude=None, longitude=None)
        with self.at(course, minutes_before=15):
            response = self.client.get(url(self.dinner))
        self.assertContains(response, host.address)
        self.assertEqual(len(markers_of(response)), 2)

    def test_no_coordinates_at_all_means_no_map_and_the_list_still_works(self):
        Team.objects.update(latitude=None, longitude=None)
        type(self.dinner).objects.update(after_party_latitude=None, after_party_longitude=None)
        response = self.client.get(url(self.dinner))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="dinner-map"')
        self.assertContains(response, "Our evening")

    def test_leaflet_with_openstreetmap_tiles(self):
        response = self.client.get(url(self.dinner))
        self.assertContains(response, "leaflet@1.9.4/dist/leaflet.js")
        self.assertContains(response, "tile.openstreetmap.org")
        self.assertContains(response, 'id="dinner-map"')
