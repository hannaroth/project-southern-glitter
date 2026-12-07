"""Issue #23: a waitlisted team replaces a team that drops out after the plan is published.

The AI is never called: plans come from the fallback rotation because `chat_json` is patched.
"""

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from matching.models import MatchPlan
from matching.rules import check_plan
from matching.services import PlanError, make_plan, next_replacement, publish_plan, replace_team, team_name
from recipes.openrouter import MissingAPIKey
from teams.models import Team
from teams.tests.helpers import make_dinner, make_user

_counter = 0


def make_team(dinner, *, status=Team.Status.REGISTERED, complete=True):
    global _counter
    _counter += 1
    return Team.objects.create(
        dinner=dinner,
        creator=make_user(f"r-host{_counter}@example.com", first_name=f"Host{_counter}"),
        partner=make_user(f"r-partner{_counter}@example.com", first_name=f"Partner{_counter}") if complete else None,
        address=f"{_counter} Test Street",
        status=status,
    )


class ReplaceTestCase(TestCase):
    def setUp(self):
        patcher = patch("matching.ai.chat_json", side_effect=MissingAPIKey("not in tests"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.dinner = make_dinner(team_cap=9, deadline_in=timedelta(days=-1))
        self.teams = [make_team(self.dinner) for _ in range(9)]
        self.incomplete = make_team(self.dinner, status=Team.Status.WAITLISTED, complete=False)
        self.first = make_team(self.dinner, status=Team.Status.WAITLISTED)
        self.second = make_team(self.dinner, status=Team.Status.WAITLISTED)

    def publish(self):
        with self.assertLogs("matching.ai", "WARNING"):
            make_plan(self.dinner)
        return publish_plan(self.dinner)

    def stops_of(self, plan, team):
        """{course: (host, guests)} for the table `team` sits at in each course."""
        return {
            course: (host, guests)
            for course, tables in plan.as_plan().items()
            for host, guests in tables
            if team.pk == host or team.pk in guests
        }


class ReplaceTeamServiceTests(ReplaceTestCase):
    def test_next_replacement_is_the_first_complete_waitlisted_team(self):
        self.assertEqual(next_replacement(self.dinner), self.first)

    def test_replacement_takes_over_every_stop(self):
        plan = self.publish()
        dropped = self.teams[4]
        before = self.stops_of(plan, dropped)
        self.assertEqual(len(before), 3)

        result = replace_team(self.dinner, dropped.pk)

        self.assertEqual(result, (dropped, self.first))
        after = self.stops_of(plan, self.first)
        swap = lambda t: self.first.pk if t == dropped.pk else t  # noqa: E731
        expected = {course: (swap(host), tuple(sorted(swap(g) for g in guests))) for course, (host, guests) in before.items()}
        self.assertEqual(after, expected)
        self.assertEqual(self.stops_of(plan, dropped), {})

    def test_the_plan_stays_valid_and_published(self):
        plan = self.publish()
        replace_team(self.dinner, self.teams[0].pk)
        plan.refresh_from_db()
        self.assertTrue(plan.is_published)
        ids = [t.pk for t in self.teams[1:]] + [self.first.pk]
        self.assertEqual(check_plan(ids, plan.as_plan()), [])

    def test_nobody_elses_tables_change(self):
        plan = self.publish()
        dropped = self.teams[2]
        others = [t for t in self.teams if t != dropped]
        partners = {t.pk: self.stops_of(plan, t) for t in others}
        replace_team(self.dinner, dropped.pk)
        for team in others:
            for course, (host, guests) in self.stops_of(plan, team).items():
                old_host, old_guests = partners[team.pk][course]
                swap = lambda t: self.first.pk if t == dropped.pk else t  # noqa: E731
                self.assertEqual((host, guests), (swap(old_host), tuple(sorted(swap(g) for g in old_guests))))

    def test_statuses_change(self):
        self.publish()
        dropped = self.teams[1]
        replace_team(self.dinner, dropped.pk)
        dropped.refresh_from_db()
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual(dropped.status, Team.Status.CANCELLED)
        self.assertIsNotNone(dropped.cancelled_at)
        self.assertEqual(self.first.status, Team.Status.REGISTERED)
        self.assertEqual(self.second.status, Team.Status.WAITLISTED)
        self.assertEqual(next_replacement(self.dinner), self.second)

    def test_a_note_is_added_to_the_plan(self):
        plan = self.publish()
        replace_team(self.dinner, self.teams[3].pk)
        plan.refresh_from_db()
        self.assertIn(f"team {self.first.pk} replaced team {self.teams[3].pk}", plan.notes)

    def test_two_dropouts_use_the_waitlist_in_order(self):
        self.publish()
        replace_team(self.dinner, self.teams[0].pk)
        _, second = replace_team(self.dinner, self.teams[1].pk)
        self.assertEqual(second, self.second)

    def test_refused_before_the_plan_is_published(self):
        with self.assertLogs("matching.ai", "WARNING"):
            make_plan(self.dinner)  # draft only
        with self.assertRaisesMessage(PlanError, "published plan"):
            replace_team(self.dinner, self.teams[0].pk)
        self.assertEqual(Team.objects.get(pk=self.first.pk).status, Team.Status.WAITLISTED)

    def test_refused_without_a_complete_waitlisted_team(self):
        plan = self.publish()
        self.first.delete()
        self.second.delete()
        before = plan.as_plan()
        with self.assertRaisesMessage(PlanError, "No waitlisted team with a partner"):
            replace_team(self.dinner, self.teams[0].pk)
        self.assertEqual(plan.as_plan(), before)
        self.assertEqual(Team.objects.get(pk=self.teams[0].pk).status, Team.Status.REGISTERED)

    def test_refused_for_a_team_not_in_the_plan(self):
        self.publish()
        for team in (self.first, self.incomplete):
            with self.subTest(team=team.pk), self.assertRaisesMessage(PlanError, "isn't part of"):
                replace_team(self.dinner, team.pk)
        other_dinner_team = make_team(make_dinner(title="Other"))
        with self.assertRaisesMessage(PlanError, "isn't part of"):
            replace_team(self.dinner, other_dinner_team.pk)

    def test_refused_after_the_dinner(self):
        self.publish()
        self.dinner.date = timezone.localdate() - timedelta(days=1)
        self.dinner.save(update_fields=["date"])
        with self.assertRaisesMessage(PlanError, "over"):
            replace_team(self.dinner, self.teams[0].pk)

    def test_replacement_sees_the_evening_and_the_dropped_team_does_not(self):
        self.publish()
        dropped = self.teams[5]
        replace_team(self.dinner, dropped.pk)
        url = reverse("matching:my_dinner", args=[self.dinner.pk])
        self.client.force_login(self.first.creator)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(dropped.creator)
        self.assertEqual(self.client.get(url).status_code, 404)


class ReplaceTeamPageTests(ReplaceTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("boss@example.com", is_staff=True)
        self.plan_url = reverse("matching:plan", args=[self.dinner.pk])
        self.url = reverse("matching:replace_team", args=[self.dinner.pk])

    def test_url(self):
        self.assertEqual(self.url, f"/dinners/{self.dinner.pk}/plan/replace/")

    def test_only_staff(self):
        self.publish()
        self.assertEqual(self.client.post(self.url, {"team": self.teams[0].pk}).status_code, 403)
        self.client.force_login(self.teams[0].creator)
        self.assertEqual(self.client.post(self.url, {"team": self.teams[0].pk}).status_code, 403)
        self.assertEqual(Team.objects.get(pk=self.teams[0].pk).status, Team.Status.REGISTERED)

    def test_the_dinners_organizer_may_replace_another_organizer_may_not(self):
        self.publish()
        organizer = make_user("org@example.com", is_organizer=True)
        other = make_user("other-org@example.com", is_organizer=True)
        self.dinner.organizer = organizer
        self.dinner.save(update_fields=["organizer"])
        self.client.force_login(other)
        self.assertEqual(self.client.post(self.url, {"team": self.teams[0].pk}).status_code, 403)
        self.assertEqual(Team.objects.get(pk=self.teams[0].pk).status, Team.Status.REGISTERED)
        self.client.force_login(organizer)
        response = self.client.post(self.url, {"team": self.teams[0].pk}, follow=True)
        self.assertContains(response, "take over from")
        self.assertEqual(Team.objects.get(pk=self.teams[0].pk).status, Team.Status.CANCELLED)

    def test_unknown_dinner(self):
        url = reverse("matching:replace_team", args=[999999])
        self.assertEqual(self.client.post(url, {"team": 1}).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(url, {"team": 1}).status_code, 404)

    def test_get_is_not_allowed(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_published_plan_page_offers_the_replacement(self):
        self.publish()
        self.client.force_login(self.admin)
        response = self.client.get(self.plan_url)
        self.assertContains(response, 'id="replace"')
        self.assertContains(response, escape(team_name(self.first)))
        self.assertContains(response, f'action="{self.url}"')
        for team in self.teams:
            self.assertContains(response, f'<option value="{team.pk}">')

    def test_draft_plan_page_has_no_replace_form(self):
        with self.assertLogs("matching.ai", "WARNING"):
            make_plan(self.dinner)
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(self.plan_url), 'id="replace"')

    def test_no_replacement_left_is_explained(self):
        self.publish()
        Team.objects.filter(status=Team.Status.WAITLISTED).delete()
        self.client.force_login(self.admin)
        response = self.client.get(self.plan_url)
        self.assertContains(response, 'id="no-replacement"')
        self.assertNotContains(response, f'action="{self.url}"')

    def test_post_replaces_and_says_so(self):
        self.publish()
        self.client.force_login(self.admin)
        response = self.client.post(self.url, {"team": self.teams[0].pk}, follow=True)
        self.assertRedirects(response, self.plan_url)
        self.assertContains(response, "take over from")
        self.assertEqual(Team.objects.get(pk=self.teams[0].pk).status, Team.Status.CANCELLED)

    def test_post_error_is_shown(self):
        self.client.force_login(self.admin)
        response = self.client.post(self.url, {"team": self.teams[0].pk}, follow=True)
        self.assertContains(response, "published plan")
        self.assertFalse(MatchPlan.objects.exists())

    def test_bad_team_value_is_400(self):
        self.publish()
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.url, {"team": "x"}).status_code, 400)
