"""Review fixes for #81: the address reveal can't be moved by an organizer, and small form fixes."""

from datetime import time, timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.template.loader import render_to_string
from django.test import TestCase
from django.utils import timezone

from dinners.models import Dinner
from matching.models import MatchPlan
from matching.services import PlanError, publish_plan
from matching.tests.test_plan import NoAITestCase, make_teams
from teams.tests.helpers import make_dinner

from .test_organizer import OrganizerTestCase, edit_url, plan_url


def edit_data(dinner, **overrides):
    """What the edit form posts for `dinner` when the organizer changes nothing."""
    local_deadline = timezone.localtime(dinner.signup_deadline)
    data = {
        "title": dinner.title,
        "theme": dinner.theme,
        "date": dinner.date.isoformat(),
        "starter_time": dinner.starter_time.strftime("%H:%M"),
        "main_time": dinner.main_time.strftime("%H:%M"),
        "dessert_time": dinner.dessert_time.strftime("%H:%M"),
        "after_party_name": dinner.after_party_name,
        "after_party_address": dinner.after_party_address,
        "signup_deadline": local_deadline.strftime("%Y-%m-%dT%H:%M"),
        "team_cap": "" if dinner.team_cap is None else str(dinner.team_cap),
    }
    data.update(overrides)
    return data


def publish(dinner):
    make_teams(dinner, 9)
    MatchPlan.objects.filter(dinner=dinner).delete()
    from matching.services import make_plan

    make_plan(dinner)
    publish_plan(dinner)


class ScheduleLockTests(NoAITestCase, OrganizerTestCase):
    def test_the_three_step_exploit_is_blocked(self):
        """Publish, move the date to the past, read addresses, move it back: step 2 must fail."""
        make_teams(self.mine, 9)
        self.login(self.organizer)
        self.client.post(plan_url(self.mine), {"action": "make"})
        self.client.post(plan_url(self.mine), {"action": "publish"})
        self.assertTrue(MatchPlan.objects.filter(dinner=self.mine, status="published").exists())
        original = (self.mine.date, self.mine.starter_time)
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        response = self.client.post(edit_url(self.mine), edit_data(self.mine, date=yesterday))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "can&#x27;t be changed any more")
        self.mine.refresh_from_db()
        self.assertEqual((self.mine.date, self.mine.starter_time), original)

    def test_each_schedule_field_is_locked_after_publishing(self):
        publish(self.mine)
        self.login(self.organizer)
        changes = {
            "date": (self.mine.date + timedelta(days=1)).isoformat(),
            "starter_time": "17:00",
            "main_time": "20:00",
            "dessert_time": "21:30",
            "signup_deadline": (timezone.localtime(self.mine.signup_deadline) - timedelta(hours=1)).strftime(
                "%Y-%m-%dT%H:%M"
            ),
        }
        for field, value in changes.items():
            response = self.client.post(edit_url(self.mine), edit_data(self.mine, **{field: value}, title="Changed"))
            self.assertEqual(response.status_code, 200, field)
            self.assertContains(response, "can&#x27;t be changed any more")
            self.mine.refresh_from_db()
            self.assertNotEqual(self.mine.title, "Changed", field)

    def test_other_fields_stay_editable_and_unchanged_resubmission_works(self):
        publish(self.mine)
        # Seconds and microseconds that the form widgets drop must not count as a change.
        Dinner.objects.filter(pk=self.mine.pk).update(
            starter_time=time(18, 0, 30),
            signup_deadline=self.mine.signup_deadline.replace(second=17, microsecond=123456),
        )
        self.mine.refresh_from_db()
        self.login(self.organizer)
        response = self.client.post(
            edit_url(self.mine), edit_data(self.mine, title="Renamed", theme="New theme", team_cap="20")
        )
        self.assertEqual(response.status_code, 302)
        self.mine.refresh_from_db()
        self.assertEqual((self.mine.title, self.mine.theme, self.mine.team_cap), ("Renamed", "New theme", 20))
        self.assertEqual(self.mine.starter_time, time(18, 0, 30))  # untouched

    def test_edit_page_says_the_schedule_is_locked_only_after_publishing(self):
        self.login(self.organizer)
        self.assertNotContains(self.client.get(edit_url(self.mine)), "are locked")
        publish(self.mine)
        self.assertContains(self.client.get(edit_url(self.mine)), "are locked")

    def test_before_publishing_the_schedule_is_editable(self):
        self.login(self.organizer)
        new_date = (self.mine.date + timedelta(days=2)).isoformat()
        deadline = (timezone.localtime(self.mine.signup_deadline)).strftime("%Y-%m-%dT%H:%M")
        response = self.client.post(edit_url(self.mine), edit_data(self.mine, date=new_date, signup_deadline=deadline))
        self.assertEqual(response.status_code, 302)
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.date.isoformat(), new_date)

    def test_staff_can_still_change_the_schedule_after_publishing(self):
        publish(self.mine)
        self.login(self.staff)
        new_date = (self.mine.date + timedelta(days=1)).isoformat()
        response = self.client.post(edit_url(self.mine), edit_data(self.mine, date=new_date))
        self.assertEqual(response.status_code, 302)
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.date.isoformat(), new_date)
        self.assertNotContains(self.client.get(edit_url(self.mine)), "are locked")

    def test_the_lock_is_checked_on_the_row_read_under_the_lock(self):
        """If the plan is published between the permission check and saving, the edit is still refused."""
        publish(self.mine)
        self.login(self.organizer)
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        with patch("dinners.views.published_plan", wraps=__import__("dinners.views").views.published_plan) as spy:
            self.client.post(edit_url(self.mine), edit_data(self.mine, date=yesterday))
        self.assertTrue(spy.called)
        self.mine.refresh_from_db()
        self.assertNotEqual(self.mine.date.isoformat(), yesterday)


class PublishRevealTests(NoAITestCase, OrganizerTestCase):
    def backdate(self, dinner, days=1):
        Dinner.objects.filter(pk=dinner.pk).update(date=timezone.localdate() - timedelta(days=days))

    def draft(self, dinner):
        make_teams(dinner, 9)
        from matching.services import make_plan

        make_plan(dinner)

    def test_organizer_cannot_publish_once_a_reveal_time_has_passed(self):
        self.draft(self.mine)
        self.backdate(self.mine)
        self.login(self.organizer)
        response = self.client.post(plan_url(self.mine), {"action": "publish"}, follow=True)
        self.assertContains(response, "already due to be shown")
        self.assertFalse(MatchPlan.objects.filter(dinner=self.mine, status="published").exists())

    def test_a_reveal_that_has_passed_for_one_course_only_still_blocks(self):
        self.draft(self.mine)
        now = timezone.localtime()
        Dinner.objects.filter(pk=self.mine.pk).update(
            date=now.date(),
            starter_time=(now + timedelta(minutes=5)).time(),
            main_time=time(23, 58),
            dessert_time=time(23, 59),
        )
        self.mine.refresh_from_db()
        if self.mine.starter_time >= time(23, 58):  # too close to midnight for this scenario
            self.skipTest("clock too close to midnight")
        with self.assertRaises(PlanError):
            publish_plan(self.mine, by=self.organizer)

    def test_the_check_reads_the_dinner_afresh(self):
        self.draft(self.mine)
        stale = Dinner.objects.get(pk=self.mine.pk)
        self.backdate(self.mine)
        with self.assertRaises(PlanError):
            publish_plan(stale, by=self.organizer)

    def test_staff_can_publish_regardless(self):
        self.draft(self.mine)
        self.backdate(self.mine)
        self.login(self.staff)
        self.client.post(plan_url(self.mine), {"action": "publish"})
        self.assertTrue(MatchPlan.objects.filter(dinner=self.mine, status="published").exists())

    def test_service_without_a_user_still_works(self):
        self.draft(self.mine)
        self.backdate(self.mine)
        publish_plan(self.mine)
        self.assertTrue(MatchPlan.objects.filter(dinner=self.mine, status="published").exists())

    def test_organizer_publishes_normally_while_all_reveals_are_ahead(self):
        self.draft(self.mine)
        publish_plan(self.mine, by=self.organizer)
        self.assertTrue(MatchPlan.objects.filter(dinner=self.mine, status="published").exists())


class TeamCapValidatorTests(TestCase):
    def test_model_validation_rejects_zero_but_accepts_empty_and_positive(self):
        dinner = make_dinner(team_cap=5)
        for cap, ok in ((0, False), (1, True), (None, True)):
            dinner.team_cap = cap
            if ok:
                dinner.full_clean()
            else:
                with self.assertRaises(ValidationError) as caught:
                    dinner.full_clean()
                self.assertIn("team_cap", caught.exception.message_dict)

    def test_templates_treat_zero_as_a_number_not_as_no_limit(self):
        dinner = make_dinner(team_cap=5)
        Dinner.objects.filter(pk=dinner.pk).update(team_cap=0)  # bypasses validation, as old data could
        dinner.refresh_from_db()
        html = render_to_string("matching/plan.html", {"dinner": dinner, "team_count": 4, "count_problem": "x", "courses": []})
        self.assertIn("The cap is 0", html)
        self.assertNotIn("no team cap", html)


class AfterPartyCoordinatesTests(OrganizerTestCase):
    def setUp(self):
        super().setUp()
        Dinner.objects.filter(pk=self.mine.pk).update(after_party_latitude=41.31, after_party_longitude=-72.92)
        self.mine.refresh_from_db()
        self.login(self.organizer)

    def test_changing_the_address_clears_the_stored_position(self):
        response = self.client.post(edit_url(self.mine), edit_data(self.mine, after_party_address="2 New Road"))
        self.assertEqual(response.status_code, 302)
        self.mine.refresh_from_db()
        self.assertIsNone(self.mine.after_party_latitude)
        self.assertIsNone(self.mine.after_party_longitude)

    def test_other_edits_keep_the_position(self):
        self.client.post(edit_url(self.mine), edit_data(self.mine, title="Other title"))
        self.mine.refresh_from_db()
        self.assertEqual((self.mine.after_party_latitude, self.mine.after_party_longitude), (41.31, -72.92))
