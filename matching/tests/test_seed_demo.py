"""The seed's "Matching Demo" dinner with a published plan (#17, contract 5.2)."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from dinners.models import Dinner
from dinners.tests.test_seed import ADMIN_PW, MEMBER_PW, run_seed
from matching.models import MatchPlan, Stop
from matching.rules import check_plan
from matching.services import matched_teams
from teams.models import Team

User = get_user_model()


def demo_state():
    dinner = Dinner.objects.get(title="Matching Demo")
    return (
        list(Dinner.objects.filter(pk=dinner.pk).values_list()),
        list(Team.objects.filter(dinner=dinner).order_by("pk").values_list()),
        list(MatchPlan.objects.order_by("pk").values_list()),
        list(Stop.objects.order_by("pk").values_list("pk", "plan_id", "course", "host_team_id")),
        list(Stop.guest_teams.through.objects.order_by("pk").values_list("stop_id", "team_id")),
    )


class MatchingDemoSeedTests(TestCase):
    def test_demo_dinner_with_9_complete_registered_teams(self):
        run_seed()
        dinner = Dinner.objects.get(title="Matching Demo")
        self.assertGreaterEqual(dinner.date, timezone.localdate())
        self.assertLess(dinner.signup_deadline, timezone.now())
        teams = Team.objects.filter(dinner=dinner)
        self.assertEqual(teams.count(), 9)
        self.assertEqual(matched_teams(dinner).count(), 9)
        for team in teams:
            for user in (team.creator, team.partner):
                self.assertTrue(user.email.endswith("@example.com"), user.email)

    def test_member_grader_is_in_a_demo_team(self):
        run_seed()
        member = User.objects.get(email="member@example.com")
        team = Team.objects.get(dinner__title="Matching Demo", creator=member)
        self.assertTrue(team.is_complete)
        self.assertEqual(team.status, Team.Status.REGISTERED)

    def test_fake_participants_cannot_log_in(self):
        run_seed()
        fakes = User.objects.exclude(email__in=["admin@example.com", "member@example.com"])
        self.assertEqual(fakes.count(), 17)
        for user in fakes:
            self.assertFalse(user.has_usable_password())
            self.assertFalse(user.is_staff)

    def test_published_fallback_plan_that_passes_the_rules(self):
        run_seed()
        dinner = Dinner.objects.get(title="Matching Demo")
        plan = MatchPlan.objects.get(dinner=dinner)
        self.assertEqual(plan.status, "published")
        self.assertEqual(plan.source, "fallback")
        self.assertIsNotNone(plan.published_at)
        team_ids = list(matched_teams(dinner).values_list("pk", flat=True))
        self.assertEqual(check_plan(team_ids, plan.as_plan()), [])

    def test_second_run_changes_nothing(self):
        run_seed()
        before = demo_state()
        output = run_seed()
        self.assertEqual(demo_state(), before)
        self.assertIn("Matching Demo: unchanged", output)
        self.assertEqual(MatchPlan.objects.count(), 1)

    def test_broken_demo_is_repaired(self):
        run_seed()
        dinner = Dinner.objects.get(title="Matching Demo")
        team = Team.objects.filter(dinner=dinner).last()
        team.status = Team.Status.CANCELLED
        team.save()
        MatchPlan.objects.all().delete()
        run_seed()
        self.assertEqual(matched_teams(dinner).count(), 9)
        self.assertEqual(MatchPlan.objects.filter(dinner=dinner, status="published").count(), 1)

    def test_admin_can_open_the_demo_plan_page(self):
        run_seed()
        dinner = Dinner.objects.get(title="Matching Demo")
        self.client.login(username="admin@example.com", password=ADMIN_PW)
        response = self.client.get(f"/dinners/{dinner.pk}/plan/")
        self.assertContains(response, "Published plan")
        self.assertContains(response, "Max &amp; Mia")

    def test_seed_never_calls_the_ai(self):
        with patch("matching.ai.chat_json") as chat_json:
            run_seed()
        chat_json.assert_not_called()
        plan = MatchPlan.objects.get(dinner__title="Matching Demo")
        self.assertEqual(plan.source, "fallback")


class MatchingDemoCoordinatesTests(TestCase):
    def test_demo_teams_and_after_party_have_fixed_new_haven_coordinates(self):
        with patch("teams.geocode.geocode") as geocode:
            run_seed()
        geocode.assert_not_called()
        dinner = Dinner.objects.get(title="Matching Demo")
        self.assertIsNotNone(dinner.after_party_latitude)
        for team in Team.objects.filter(dinner=dinner):
            self.assertTrue(41.2 < team.latitude < 41.4, team.latitude)
            self.assertTrue(-73.1 < team.longitude < -72.8, team.longitude)

    def test_member_grader_sees_a_map_on_my_dinner(self):
        run_seed()
        dinner = Dinner.objects.get(title="Matching Demo")
        self.client.login(username="member@example.com", password=MEMBER_PW)
        response = self.client.get(f"/dinners/{dinner.pk}/my-dinner/")
        self.assertContains(response, 'id="dinner-map"')
        self.assertContains(response, "11 Demo Street")
        # The dinner is days away, so only our own table and the after-party are on the map.
        self.assertEqual(len(response.context["markers"]), 2)

    def test_coordinates_are_repaired_and_stable(self):
        run_seed()
        Team.objects.update(latitude=None, longitude=None)
        run_seed()
        self.assertFalse(Team.objects.filter(dinner__title="Matching Demo", latitude__isnull=True).exists())
