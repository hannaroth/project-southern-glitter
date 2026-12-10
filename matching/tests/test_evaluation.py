"""Issue #34: the matching evaluation set. The LLM is never called: `matching.ai.chat_json` is always patched."""

import json
import os
from datetime import timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from matching import evaluation
from matching.ai import propose_from_data
from matching.evaluation import (
    DAILY_AI_RUNS,
    SCENARIOS,
    SCENARIOS_BY_KEY,
    Scenario,
    ScenarioTeam,
    distance_rows,
    fallback_score,
    score_plan,
    summary,
)
from matching.models import EvaluationRun
from matching.rules import NO_PREFERENCE, check_plan, fallback_plan, team_count_problem
from recipes.openrouter import DEFAULT_MODEL, MissingAPIKey
from teams.tests.helpers import make_user

CHAT = "matching.ai.chat_json"


def numbered(plan):
    """A plan as the AI would send it back: JSON lists."""
    return json.loads(json.dumps(plan))


def other_valid_plan(n):
    """A valid plan in team numbers 1..n that differs from the fallback rotation."""
    plan = fallback_plan(range(1, n + 1))
    plan["starter"], plan["dessert"] = plan["dessert"], plan["starter"]
    return numbered(plan)


def broken_plan(n):
    plan = other_valid_plan(n)
    plan["main"][0][1][0] = plan["main"][1][1][0]
    return plan


def same_place_scenario(n=9, wish=NO_PREFERENCE):
    return Scenario("test", "Test", "", tuple(ScenarioTeam(wish, 41.31, -72.92) for _ in range(n)))


class ScenarioTests(SimpleTestCase):
    def test_every_scenario_can_be_matched(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario.key):
                self.assertIsNone(team_count_problem(len(scenario.teams)))

    def test_keys_are_unique_and_short(self):
        self.assertEqual(len(SCENARIOS_BY_KEY), len(SCENARIOS))
        for key in SCENARIOS_BY_KEY:
            self.assertLessEqual(len(key), 40)  # EvaluationRun.scenario

    def test_teams_are_in_new_haven(self):
        for scenario in SCENARIOS:
            for team in scenario.teams:
                if team.point is not None:
                    self.assertTrue(41.27 < team.latitude < 41.36 and -73.0 < team.longitude < -72.85, scenario.key)

    def test_scenarios_hold_no_personal_data(self):
        self.assertEqual(set(ScenarioTeam.__dataclass_fields__), {"preferred_course", "latitude", "longitude"})

    def test_the_same_every_time(self):
        self.assertEqual(
            evaluation._teams("x", [evaluation.YALE] * 3, ["main"] * 3),
            evaluation._teams("x", [evaluation.YALE] * 3, ["main"] * 3),
        )

    def test_missing_coordinates_scenario_has_unknown_points(self):
        teams = SCENARIOS_BY_KEY["missing-coordinates-12"].teams
        self.assertEqual(sum(team.point is None for team in teams), 2)

    def test_distance_rows(self):
        scenario = SCENARIOS_BY_KEY["missing-coordinates-12"]
        rows = distance_rows(scenario)
        n = len(scenario.teams)
        self.assertEqual((len(rows), len(rows[0])), (n, n))
        for i in range(n):
            self.assertEqual(rows[i][i], 0.0)
            for j in range(n):
                self.assertEqual(rows[i][j], rows[j][i])
        self.assertIsNone(rows[3][0])  # team 4 has no coordinates
        self.assertIsNotNone(rows[0][1])


class ScoreTests(SimpleTestCase):
    def test_fallback_is_valid_for_every_scenario(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario.key):
                score = fallback_score(scenario)
                self.assertTrue(score.valid)
                self.assertGreater(score.total_km, 0)
                self.assertGreaterEqual(score.total_km, score.longest_leg_km)

    def test_two_legs_per_team(self):
        scenario = same_place_scenario()
        score = score_plan(fallback_plan(range(1, 10)), scenario)
        self.assertEqual((score.valid, score.total_km, score.longest_leg_km, score.unknown_legs), (True, 0.0, 0.0, 0))

    def test_km_add_up_the_walks(self):
        # Team 1 lives 1° of latitude away; everyone else lives together.
        teams = [ScenarioTeam(NO_PREFERENCE, 41.31, -72.92) for _ in range(9)]
        teams[0] = ScenarioTeam(NO_PREFERENCE, 42.31, -72.92)
        scenario = Scenario("t", "T", "", tuple(teams))
        plan = fallback_plan(range(1, 10))
        score = score_plan(plan, scenario)
        # Team 1 hosts one course; every team that eats there walks to it and away from it,
        # except when team 1's course is first or last for them.
        self.assertGreater(score.total_km, 111)
        self.assertAlmostEqual(score.longest_leg_km, 111.2, delta=0.5)

    def test_unknown_points_are_counted_not_added(self):
        score = fallback_score(SCENARIOS_BY_KEY["missing-coordinates-12"])
        self.assertTrue(score.valid)
        self.assertGreater(score.unknown_legs, 0)

    def test_preference_hits(self):
        scenario = same_place_scenario(wish="dessert")
        score = score_plan(fallback_plan(range(1, 10)), scenario)
        self.assertEqual((score.preference_hits, score.preference_wishes), (3, 9))  # only 3 can host dessert
        self.assertEqual(score_plan(fallback_plan(range(1, 10)), same_place_scenario()).preference_wishes, 0)

    def test_invalid_or_missing_plan(self):
        scenario = same_place_scenario()
        self.assertFalse(score_plan(None, scenario).valid)
        bad = broken_plan(9)
        self.assertTrue(check_plan(list(range(1, 10)), bad))
        self.assertFalse(score_plan(bad, scenario).valid)

    def test_summary(self):
        scenario = SCENARIOS[0]
        runs = [
            EvaluationRun(scenario=scenario.key, source="ai", ai_km=10.0, ai_longest_leg_km=2.0, ai_preference_hits=6),
            EvaluationRun(scenario=scenario.key, source="ai", ai_km=12.0, ai_longest_leg_km=3.0, ai_preference_hits=7),
            EvaluationRun(scenario=scenario.key, source="fallback"),
            EvaluationRun(scenario="other", source="ai", ai_km=99.0, ai_longest_leg_km=9.0, ai_preference_hits=0),
        ]
        self.assertEqual(
            summary(runs, scenario),
            {
                "runs": 3,
                "valid": 2,
                "valid_percent": 67,
                "avg_ai_km": 11.0,
                "avg_ai_longest_km": 2.5,
                "avg_ai_hits": 6.5,
            },
        )
        self.assertEqual(summary([], scenario)["valid_percent"], None)


class ProposeFromDataTests(SimpleTestCase):
    """The AI loop without the database. `propose_plan` itself is covered, unchanged, by test_ai.py."""

    def setUp(self):
        self.scenario = SCENARIOS_BY_KEY["compact-9"]

    def propose(self):
        return propose_from_data(self.scenario.preferences, distance_rows(self.scenario))

    def test_valid_reply(self):
        reply = other_valid_plan(9)
        with patch(CHAT, return_value=reply) as chat:
            plan, reason, calls = self.propose()
        self.assertEqual((reason, calls, chat.call_count), ("", 1, 1))
        self.assertEqual(check_plan(list(range(1, 10)), plan), [])

    def test_prompt_has_preferences_and_distances_only(self):
        with patch(CHAT, return_value=other_valid_plan(9)) as chat:
            self.propose()
        data = json.loads(chat.call_args.args[0][1]["content"])
        self.assertEqual(set(data), {"teams", "distances_km"})
        self.assertEqual([t["preferred_course"] for t in data["teams"]], self.scenario.preferences)

    def test_broken_twice(self):
        with self.assertLogs("matching.ai", "WARNING"), patch(CHAT, return_value=broken_plan(9)) as chat:
            plan, reason, calls = self.propose()
        self.assertIsNone(plan)
        self.assertEqual((calls, chat.call_count), (2, 2))
        self.assertIn("broke the rules twice", reason)

    def test_unavailable(self):
        with self.assertLogs("matching.ai", "WARNING"), patch(CHAT, side_effect=MissingAPIKey("no key")):
            plan, reason, calls = self.propose()
        self.assertEqual((plan, calls), (None, 1))
        self.assertIn("unavailable", reason)


class EvaluationPageTests(TestCase):
    def setUp(self):
        patcher = patch(CHAT, side_effect=MissingAPIKey("not in tests"))
        self.chat_json = patcher.start()
        self.addCleanup(patcher.stop)
        self.url = "/matching/evaluation/"
        self.admin = make_user("boss@example.com", is_staff=True)
        self.member = make_user("someone@example.com")

    def run_post(self, key="compact-9"):
        return self.client.post(self.url, {"scenario": key}, follow=True)

    def test_url_name(self):
        self.assertEqual(reverse("matching:evaluation"), self.url)

    def test_anonymous_and_participants_get_403(self):
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"scenario": "compact-9"}).status_code, 403)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"scenario": "compact-9"}).status_code, 403)
        self.assertFalse(EvaluationRun.objects.exists())
        self.chat_json.assert_not_called()

    def test_staff_see_every_scenario_without_calling_the_ai(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        for scenario in SCENARIOS:
            self.assertContains(response, scenario.title)
            self.assertContains(response, f'value="{scenario.key}"')
            self.assertContains(response, str(fallback_score(scenario).total_km))
        self.assertContains(response, f"AI runs left today: <strong>{DAILY_AI_RUNS}</strong>")
        self.chat_json.assert_not_called()

    def test_valid_ai_run_is_stored(self):
        self.client.force_login(self.admin)
        self.chat_json.side_effect = None
        self.chat_json.return_value = other_valid_plan(9)
        with patch.dict(os.environ, {"OPENROUTER_MODEL": "test/model-x", "OPENROUTER_REASONING": "low"}):
            response = self.run_post()
        run = EvaluationRun.objects.get()
        self.assertEqual(self.chat_json.call_count, 1)
        self.assertEqual((run.scenario, run.model_name, run.source, run.ai_calls), ("compact-9", "test/model-x (thinking low)", "ai", 1))
        self.assertTrue(run.ai_valid)
        self.assertIsNotNone(run.ai_km)
        self.assertEqual(run.fallback_km, fallback_score(SCENARIOS_BY_KEY["compact-9"]).total_km)
        self.assertContains(response, "the AI&#x27;s plan is valid")
        self.assertContains(response, "test/model-x (thinking low)")

    def test_failed_ai_run_is_stored_as_not_valid(self):
        self.client.force_login(self.admin)
        with self.assertLogs("matching.ai", "WARNING"), patch.dict(os.environ, {"OPENROUTER_MODEL": "", "OPENROUTER_REASONING": ""}):
            response = self.run_post("two-areas-12")
        run = EvaluationRun.objects.get()
        self.assertEqual((run.source, run.model_name), ("fallback", f"{DEFAULT_MODEL} (thinking off)"))
        self.assertFalse(run.ai_valid)
        self.assertIsNone(run.ai_km)
        self.assertIn("unavailable", run.notes)
        self.assertNotIn("not in tests", run.notes)  # the exception's message is never stored
        self.assertContains(response, "no valid AI plan")

    def test_unknown_scenario_is_400(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.url, {"scenario": "nope"}).status_code, 400)
        self.assertFalse(EvaluationRun.objects.exists())

    def make_runs(self, count, created_at=None):
        for _ in range(count):
            run = EvaluationRun.objects.create(
                scenario="compact-9",
                model_name="m",
                source="fallback",
                fallback_km=1.0,
                fallback_longest_leg_km=1.0,
                fallback_preference_hits=0,
            )
            if created_at:
                EvaluationRun.objects.filter(pk=run.pk).update(created_at=created_at)

    def test_daily_limit(self):
        self.client.force_login(self.admin)
        self.make_runs(DAILY_AI_RUNS)
        response = self.run_post()
        self.chat_json.assert_not_called()
        self.assertEqual(EvaluationRun.objects.count(), DAILY_AI_RUNS)
        self.assertContains(response, "limit of 20 AI runs is reached")
        self.assertContains(self.client.get(self.url), " disabled>Run with AI")

    def test_yesterdays_runs_dont_count(self):
        self.client.force_login(self.admin)
        self.make_runs(DAILY_AI_RUNS, created_at=evaluation.start_of_today() - timedelta(minutes=1))
        self.assertEqual(evaluation.ai_runs_left_today(), DAILY_AI_RUNS)
        self.make_runs(1, created_at=timezone.now())
        self.assertEqual(evaluation.ai_runs_left_today(), DAILY_AI_RUNS - 1)

    def test_plan_page_links_here(self):
        from teams.tests.helpers import make_dinner

        dinner = make_dinner()
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(f"/dinners/{dinner.pk}/plan/"), f'href="{self.url}"')
