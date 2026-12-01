"""Issue #31: addresses to coordinates at sign-up, in the admin and with `geocode_teams`.

Nominatim is never called: `urllib.request.urlopen` is always mocked.
"""

import io
import json
from unittest.mock import MagicMock, patch

from django.contrib.admin.sites import AdminSite
from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse

from teams.admin import TeamAdmin
from teams.geocode import SEARCH_URL, USER_AGENT, build_query, geocode
from teams.models import Team

from .helpers import make_dinner, make_user

URLOPEN = "teams.geocode.urllib.request.urlopen"


def reply(payload):
    """A mocked urlopen result whose body is `payload` as JSON."""
    response = MagicMock()
    response.read.return_value = json.dumps(payload).encode("utf-8")
    response.__enter__.return_value = response
    return response


FOUND = [{"lat": "41.3083", "lon": "-72.9279"}]


class BuildQueryTests(SimpleTestCase):
    def test_bare_street_gets_new_haven(self):
        self.assertEqual(build_query("12 Elm St"), "12 Elm St, New Haven, CT")

    def test_address_with_a_comma_is_untouched(self):
        self.assertEqual(build_query("12 Elm St, Hamden, CT"), "12 Elm St, Hamden, CT")

    def test_whitespace_is_collapsed(self):
        self.assertEqual(build_query("  12   Elm\nSt  "), "12 Elm St, New Haven, CT")

    def test_blank(self):
        self.assertEqual(build_query(""), "")
        self.assertEqual(build_query("   "), "")
        self.assertEqual(build_query(None), "")


class GeocodeTests(SimpleTestCase):
    def test_success(self):
        with patch(URLOPEN, return_value=reply(FOUND)) as urlopen:
            self.assertEqual(geocode("12 Elm St"), (41.3083, -72.9279))
        urlopen.assert_called_once()
        request = urlopen.call_args.args[0]
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 5)
        self.assertTrue(request.full_url.startswith(SEARCH_URL + "?"))
        self.assertIn("q=12+Elm+St%2C+New+Haven%2C+CT", request.full_url)
        self.assertEqual(request.get_header("User-agent"), USER_AGENT)

    def test_empty_result(self):
        with self.assertLogs("teams.geocode", "INFO"), patch(URLOPEN, return_value=reply([])):
            self.assertIsNone(geocode("Nowhere 1"))

    def test_errors_give_none(self):
        for error in (TimeoutError(), OSError("down"), ValueError("bad"), RuntimeError("12 Elm St")):
            with self.subTest(error=type(error).__name__):
                with self.assertLogs("teams.geocode", "WARNING") as logs, patch(URLOPEN, side_effect=error):
                    self.assertIsNone(geocode("12 Elm St"))
                self.assertNotIn("Elm", "\n".join(logs.output))

    def test_bad_values_give_none(self):
        payloads = [
            [{"lat": "x", "lon": "-72.9"}],
            [{"lat": "91", "lon": "-72.9"}],
            [{"lat": "nan", "lon": "-72.9"}],
            [{}],
            {},
        ]
        for payload in payloads:
            # Some of these log a warning, some (lat 91, "nan") are just rejected; keep the output quiet.
            with self.subTest(payload=payload), patch(URLOPEN, return_value=reply(payload)), patch("teams.geocode.logger"):
                self.assertIsNone(geocode("12 Elm St"))

    def test_empty_address_makes_no_call(self):
        with patch(URLOPEN) as urlopen:
            self.assertIsNone(geocode(""))
            self.assertIsNone(geocode("   "))
        urlopen.assert_not_called()


class SignupGeocodeTests(TestCase):
    def setUp(self):
        self.dinner = make_dinner()
        self.url = reverse("teams:signup", args=[self.dinner.pk])
        self.client.force_login(make_user("ann@example.com", first_name="Ann"))
        self.data = {"address": "12 Elm St", "preferred_course": "main"}

    def test_coordinates_are_stored(self):
        with patch(URLOPEN, return_value=reply(FOUND)) as urlopen:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(self.url, self.data)
        team = Team.objects.get()
        self.assertRedirects(response, reverse("teams:detail", args=[team.pk]))
        self.assertEqual((team.latitude, team.longitude), (41.3083, -72.9279))
        urlopen.assert_called_once()

    def test_failure_still_signs_up(self):
        with self.assertLogs("teams.geocode", "WARNING"), patch(URLOPEN, side_effect=TimeoutError()):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(self.url, self.data)
        team = Team.objects.get()
        self.assertRedirects(response, reverse("teams:detail", args=[team.pk]))
        self.assertEqual(team.status, Team.Status.REGISTERED)
        self.assertIsNone(team.latitude)
        self.assertIsNone(team.longitude)

    def test_invalid_form_makes_no_call(self):
        with patch(URLOPEN) as urlopen:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(self.url, {"address": "", "preferred_course": "main"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Team.objects.exists())
        urlopen.assert_not_called()


class AdminGeocodeTests(TestCase):
    def setUp(self):
        self.team = Team.objects.create(
            dinner=make_dinner(),
            creator=make_user("ann@example.com"),
            address="1 Old St",
            latitude=41.0,
            longitude=-72.0,
        )
        self.admin = TeamAdmin(Team, AdminSite())
        self.request = RequestFactory().post("/")
        self.request.user = make_user("admin@example.com", is_staff=True, is_superuser=True)

    def save(self, changed):
        form = MagicMock(changed_data=changed)
        with self.captureOnCommitCallbacks(execute=True):
            self.admin.save_model(self.request, self.team, form, change=True)
        self.team.refresh_from_db()

    def test_changed_address_is_geocoded_again(self):
        self.team.address = "12 Elm St"
        with patch(URLOPEN, return_value=reply(FOUND)) as urlopen:
            self.save(["address"])
        urlopen.assert_called_once()
        self.assertEqual((self.team.latitude, self.team.longitude), (41.3083, -72.9279))

    def test_other_change_keeps_coordinates(self):
        self.team.dietary_notes = "No cilantro"
        with patch(URLOPEN) as urlopen:
            self.save(["dietary_notes"])
        urlopen.assert_not_called()
        self.assertEqual((self.team.latitude, self.team.longitude), (41.0, -72.0))


@patch("teams.management.commands.geocode_teams.PAUSE_SECONDS", 0)
class GeocodeTeamsCommandTests(TestCase):
    def setUp(self):
        dinner = make_dinner()
        self.done = Team.objects.create(
            dinner=dinner, creator=make_user("a@example.com"), address="1 A St", latitude=41.0, longitude=-72.0
        )
        self.missing = Team.objects.create(dinner=dinner, creator=make_user("b@example.com"), address="2 B St")

    def run_command(self):
        out = io.StringIO()
        call_command("geocode_teams", stdout=out)
        return out.getvalue()

    def test_fills_only_missing_coordinates_and_is_safe_to_run_twice(self):
        with patch(URLOPEN, return_value=reply(FOUND)) as urlopen:
            output = self.run_command()
        urlopen.assert_called_once()
        self.assertIn("2+B+St", urlopen.call_args.args[0].full_url)
        self.assertIn("Geocoded 1 team(s); 0 address(es) not found.", output)
        self.missing.refresh_from_db()
        self.done.refresh_from_db()
        self.assertEqual((self.missing.latitude, self.missing.longitude), (41.3083, -72.9279))
        self.assertEqual((self.done.latitude, self.done.longitude), (41.0, -72.0))

        with patch(URLOPEN) as urlopen:
            self.run_command()
        urlopen.assert_not_called()

    def test_failure_is_counted_not_raised(self):
        with self.assertLogs("teams.geocode", "WARNING"), patch(URLOPEN, side_effect=OSError()):
            output = self.run_command()
        self.assertIn("1 address(es) not found", output)
        self.missing.refresh_from_db()
        self.assertIsNone(self.missing.latitude)
