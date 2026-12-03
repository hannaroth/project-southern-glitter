"""#22 calendar export: the .ics file has the course times and the after-party, never an address."""

from datetime import date, datetime, time, timezone as dt_timezone

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from dinners.ics import _escape, _fold, build_ics, course_windows
from dinners.models import Dinner
from teams.models import Team
from teams.tests.helpers import make_dinner, make_user

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=dt_timezone.utc)


def dinner_on(day, **kw):
    """An unsaved dinner on a fixed day (December: New Haven is on UTC-5)."""
    values = dict(
        pk=7, title="Around the World", theme="Each course from a different country", date=day,
        starter_time=time(18, 0), main_time=time(19, 30), dessert_time=time(21, 0),
        after_party_name="Some Bar", after_party_address="1 Secret Street, New Haven",
    )
    values.update(kw)
    return Dinner(**values)


def unfold(text):
    return text.replace("\r\n ", "")


class IcsContentTests(SimpleTestCase):
    def setUp(self):
        self.text = build_ics(dinner_on(date(2026, 12, 12)), now=NOW)
        self.lines = unfold(self.text).split("\r\n")

    def test_is_a_calendar_with_four_events(self):
        self.assertEqual(self.lines[0], "BEGIN:VCALENDAR")
        self.assertEqual(self.lines[-2], "END:VCALENDAR")
        self.assertEqual(self.lines[-1], "")  # file ends with a line break
        self.assertEqual(self.lines.count("BEGIN:VEVENT"), 4)
        self.assertEqual(self.lines.count("END:VEVENT"), 4)
        self.assertIn("VERSION:2.0", self.lines)

    def test_uses_crlf_line_breaks_only(self):
        self.assertNotIn("\n", self.text.replace("\r\n", ""))

    def test_course_times_in_utc(self):
        # 6:00, 7:30 and 9:00 PM on Dec 12 in New Haven (UTC-5) are 23:00, 00:30 and 02:00 UTC.
        self.assertIn("DTSTART:20261212T230000Z", self.lines)
        self.assertIn("DTSTART:20261213T003000Z", self.lines)
        self.assertIn("DTSTART:20261213T020000Z", self.lines)

    def test_each_course_lasts_until_the_next(self):
        windows = course_windows(dinner_on(date(2026, 12, 12)))
        self.assertEqual(windows[0][2], windows[1][1])
        self.assertEqual(windows[1][2], windows[2][1])
        # Dessert is as long as the gap before it (90 minutes here).
        self.assertEqual((windows[2][2] - windows[2][1]).total_seconds(), 90 * 60)

    def test_after_party_starts_when_dessert_ends(self):
        self.assertIn("DTSTART:20261213T033000Z", self.lines)  # 10:30 PM New Haven
        self.assertIn("DTEND:20261213T053000Z", self.lines)  # two hours later
        self.assertIn("SUMMARY:Around the World: After-party at Some Bar", self.lines)

    def test_summaries_name_the_courses(self):
        for label in ("Starter", "Main course", "Dessert"):
            self.assertIn(f"SUMMARY:Around the World: {label}", self.lines)

    def test_no_address_anywhere(self):
        self.assertNotIn("Secret Street", self.text)
        self.assertNotIn("LOCATION", self.text)

    def test_uids_are_stable_and_unique(self):
        uids = [line for line in self.lines if line.startswith("UID:")]
        self.assertEqual(len(set(uids)), 4)
        again = unfold(build_ics(dinner_on(date(2026, 12, 12)), now=NOW)).split("\r\n")
        self.assertEqual(uids, [line for line in again if line.startswith("UID:")])

    def test_summer_time_changes_the_utc_offset(self):
        text = build_ics(dinner_on(date(2026, 7, 11)), now=NOW)
        self.assertIn("DTSTART:20260711T220000Z", text)  # 6 PM EDT is UTC-4


class EscapeAndFoldTests(SimpleTestCase):
    def test_escapes_special_characters(self):
        self.assertEqual(_escape("a, b; c\\d\ne"), "a\\, b\\; c\\\\d\\ne")

    def test_title_with_punctuation_is_escaped_in_the_file(self):
        text = build_ics(dinner_on(date(2026, 12, 12), title="Pasta, Wine; More"), now=NOW)
        self.assertIn("SUMMARY:Pasta\\, Wine\\; More: Starter", unfold(text))

    def test_long_lines_are_folded_to_75_bytes(self):
        text = build_ics(dinner_on(date(2026, 12, 12), theme="word " * 60), now=NOW)
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75)
        self.assertIn("word word", unfold(text))

    def test_folding_never_splits_a_character(self):
        folded = _fold("SUMMARY:" + "é" * 60)
        for line in folded.split("\r\n"):
            line.encode("utf-8").decode("utf-8")
            self.assertLessEqual(len(line.encode("utf-8")), 75)
        self.assertEqual(unfold(folded), "SUMMARY:" + "é" * 60)

    def test_short_lines_are_unchanged(self):
        self.assertEqual(_fold("SUMMARY:Short"), "SUMMARY:Short")


class CalendarViewTests(TestCase):
    def setUp(self):
        self.dinner = make_dinner()
        self.url = reverse("dinners:calendar", kwargs={"pk": self.dinner.pk})

    def test_download_headers_and_body(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/calendar; charset=utf-8")
        self.assertIn(f"running-dinner-{self.dinner.pk}.ics", response["Content-Disposition"])
        self.assertIn("attachment", response["Content-Disposition"])
        body = response.content.decode()
        self.assertTrue(body.startswith("BEGIN:VCALENDAR"))
        self.assertIn("Some Bar", body)
        self.assertNotIn("1 Test Street", body)

    def test_url_ends_in_calendar_ics(self):
        self.assertTrue(self.url.endswith("/calendar.ics"))

    def test_unknown_dinner_is_404(self):
        self.assertEqual(self.client.get(reverse("dinners:calendar", kwargs={"pk": 99999})).status_code, 404)

    def test_post_is_not_allowed(self):
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_no_team_address_in_the_file(self):
        Team.objects.create(
            dinner=self.dinner, creator=make_user("a@example.com"), address="12 Private Lane"
        )
        self.assertNotIn("Private Lane", self.client.get(self.url).content.decode())

    def test_one_query_for_the_dinner(self):
        with self.assertNumQueries(1):
            self.client.get(self.url)


class TeamPageLinkTests(TestCase):
    def setUp(self):
        self.dinner = make_dinner()
        self.creator = make_user("creator@example.com")
        self.team = Team.objects.create(dinner=self.dinner, creator=self.creator, address="12 Private Lane")
        self.page = reverse("teams:detail", kwargs={"pk": self.team.pk})
        self.link = reverse("dinners:calendar", kwargs={"pk": self.dinner.pk})

    def test_member_sees_the_link(self):
        self.client.force_login(self.creator)
        self.assertContains(self.client.get(self.page), self.link)

    def test_cancelled_team_has_no_link(self):
        self.team.status = Team.Status.CANCELLED
        self.team.save()
        self.client.force_login(self.creator)
        self.assertNotContains(self.client.get(self.page), self.link)
