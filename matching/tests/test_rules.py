"""#29 rule checker and #30 fallback plan (contract 5.1 of docs/sprint-3-plan.md)."""

import copy
import random
from itertools import combinations

from django.test import SimpleTestCase

from matching.rules import COURSES, check_plan, fallback_plan, team_count_problem

NINE = list(range(1, 10))


def valid_nine():
    return fallback_plan(NINE)


class FallbackPlanTests(SimpleTestCase):
    def test_valid_for_every_multiple_of_three_from_9_to_60(self):
        for n in range(9, 61, 3):
            with self.subTest(teams=n):
                teams = list(range(100, 100 + n))
                self.assertEqual(check_plan(teams, fallback_plan(teams)), [])

    def test_shape(self):
        plan = valid_nine()
        self.assertEqual(set(plan), set(COURSES))
        for course in COURSES:
            self.assertEqual(len(plan[course]), 3)
            for host, guests in plan[course]:
                self.assertEqual(len(guests), 2)

    def test_every_team_meets_six_different_teams(self):
        plan = fallback_plan(list(range(1, 16)))
        met = {t: set() for t in range(1, 16)}
        for course in COURSES:
            for host, guests in plan[course]:
                for a, b in combinations((host, *guests), 2):
                    met[a].add(b)
                    met[b].add(a)
        self.assertTrue(all(len(others) == 6 for others in met.values()))

    def test_same_input_gives_same_plan_and_order_does_not_matter(self):
        self.assertEqual(fallback_plan(NINE), fallback_plan(NINE))
        self.assertEqual(fallback_plan(NINE), fallback_plan(list(reversed(NINE))))

    def test_rejects_too_few_teams(self):
        with self.assertRaisesRegex(ValueError, "at least 9"):
            fallback_plan(list(range(6)))

    def test_rejects_count_not_multiple_of_three(self):
        with self.assertRaisesRegex(ValueError, "multiple of 3"):
            fallback_plan(list(range(10)))

    def test_rejects_duplicates(self):
        with self.assertRaisesRegex(ValueError, "duplicates"):
            fallback_plan([1, 1, 2, 3, 4, 5, 6, 7, 8])


class FallbackPreferencesTests(SimpleTestCase):
    def hosted(self, plan):
        return {host: course for course in COURSES for host, _ in plan[course]}

    def test_preferences_honoured_when_they_fit(self):
        prefs = {1: "dessert", 2: "dessert", 3: "dessert", 4: "starter", 5: "main"}
        hosted = self.hosted(fallback_plan(NINE, prefs))
        for team, course in prefs.items():
            self.assertEqual(hosted[team], course)

    def test_overbooked_course_still_gives_valid_plan(self):
        prefs = dict.fromkeys(NINE, "main")
        plan = fallback_plan(NINE, prefs)
        self.assertEqual(check_plan(NINE, plan), [])
        # The first three teams (by id) get their wish.
        self.assertEqual(sorted(host for host, _ in plan["main"]), [1, 2, 3])

    def test_no_preference_and_unknown_values_are_flexible(self):
        prefs = {1: "no_preference", 2: "brunch"}
        self.assertEqual(check_plan(NINE, fallback_plan(NINE, prefs)), [])

    def test_valid_with_random_preferences(self):
        rng = random.Random(656)
        for n in (9, 12, 21, 30, 60):
            teams = list(range(1, n + 1))
            prefs = {t: rng.choice([*COURSES, "no_preference"]) for t in teams}
            with self.subTest(teams=n):
                self.assertEqual(check_plan(teams, fallback_plan(teams, prefs)), [])


class CheckPlanTests(SimpleTestCase):
    def assertViolation(self, plan, text, teams=NINE):
        errors = check_plan(teams, plan)
        self.assertTrue(any(text in e for e in errors), errors)

    def test_valid_plan_has_no_violations(self):
        self.assertEqual(check_plan(NINE, valid_nine()), [])

    def test_too_few_teams(self):
        self.assertViolation({}, "at least 9", teams=[1, 2, 3])

    def test_not_a_multiple_of_three(self):
        self.assertViolation({}, "multiple of 3", teams=list(range(1, 11)))

    def test_duplicate_team_ids(self):
        self.assertViolation(valid_nine(), "duplicates", teams=[*NINE, 1])

    def test_missing_course(self):
        plan = valid_nine()
        del plan["dessert"]
        self.assertViolation(plan, "Missing course(s): dessert")

    def test_unknown_course(self):
        plan = valid_nine()
        plan["brunch"] = []
        self.assertViolation(plan, "Unknown course(s): brunch")

    def test_wrong_number_of_tables(self):
        plan = valid_nine()
        plan["main"] = plan["main"][:2]
        self.assertViolation(plan, "main: 2 tables, expected 3")

    def test_table_needs_two_guests(self):
        plan = valid_nine()
        host, guests = plan["starter"][0]
        plan["starter"][0] = (host, (guests[0],))
        self.assertViolation(plan, "needs exactly 2 guests")

    def test_malformed_table(self):
        plan = valid_nine()
        plan["starter"][0] = "not a table"
        self.assertViolation(plan, "must be (host, (guest, guest))")

    def test_unknown_team(self):
        plan = valid_nine()
        host, guests = plan["main"][0]
        plan["main"][0] = (host, (guests[0], 99))
        self.assertViolation(plan, "unknown team 99")

    def test_team_without_seat_in_a_course(self):
        plan = valid_nine()
        host, guests = plan["main"][0]
        plan["main"][0] = (host, (guests[0], host))
        self.assertViolation(plan, f"main: team {guests[1]} has no seat")

    def test_team_seated_twice_in_a_course(self):
        plan = valid_nine()
        host, guests = plan["main"][0]
        plan["main"][0] = (host, (guests[0], host))
        self.assertViolation(plan, f"main: team {host} is seated 2 times")

    def test_team_hosting_two_courses(self):
        plan = copy.deepcopy(valid_nine())
        # Swap the host of a dessert table with a starter host who is a guest there.
        starter_hosts = {h for h, _ in plan["starter"]}
        for i, (host, guests) in enumerate(plan["dessert"]):
            g = next((x for x in guests if x in starter_hosts), None)
            if g is not None:
                other = guests[1] if guests[0] == g else guests[0]
                plan["dessert"][i] = (g, (host, other))
                break
        self.assertViolation(plan, f"Team {g} hosts 2 courses")
        self.assertViolation(plan, f"Team {host} hosts 0 courses")

    def test_teams_meeting_twice(self):
        # Swapping two guests between main tables keeps every seat and host
        # count right, so the only possible violation is a repeated meeting.
        base = valid_nine()
        found = False
        for i in range(3):
            for j in range(i + 1, 3):
                for gi in range(2):
                    for gj in range(2):
                        plan = copy.deepcopy(base)
                        hi, gs_i = plan["main"][i]
                        hj, gs_j = plan["main"][j]
                        gs_i, gs_j = list(gs_i), list(gs_j)
                        gs_i[gi], gs_j[gj] = gs_j[gj], gs_i[gi]
                        plan["main"][i] = (hi, tuple(gs_i))
                        plan["main"][j] = (hj, tuple(gs_j))
                        errors = check_plan(NINE, plan)
                        if errors:
                            self.assertTrue(all("meet 2 times" in e for e in errors), errors)
                            found = True
        self.assertTrue(found, "expected at least one swap to make two teams meet twice")

    def test_not_a_mapping(self):
        self.assertViolation([("x",)], "must map each course")


class TeamCountProblemTests(SimpleTestCase):
    def test_messages(self):
        self.assertIsNone(team_count_problem(9))
        self.assertIsNone(team_count_problem(60))
        self.assertIn("at least 9", team_count_problem(6))
        self.assertIn("Add 2 teams or remove 1", team_count_problem(10))
        self.assertIn("Add 1 team or remove 2", team_count_problem(11))


class MalformedInputTests(SimpleTestCase):
    """check_plan must report, never raise: #33 feeds it parsed LLM JSON."""

    def assertReported(self, plan, text, teams=NINE):
        try:
            errors = check_plan(teams, plan)
        except Exception as exc:  # pragma: no cover - the point of the test
            self.fail(f"check_plan raised {exc!r}")
        self.assertTrue(any(text in e for e in errors), errors)

    def test_string_team_id(self):
        plan = valid_nine()
        host, guests = plan["starter"][0]
        plan["starter"][0] = (str(host), guests)
        self.assertReported(plan, f"{str(host)!r} must be a team id")

    def test_float_and_bool_ids(self):
        plan = valid_nine()
        host, (g1, g2) = plan["main"][0]
        plan["main"][0] = (host, (float(g1), True))
        self.assertReported(plan, "must be a team id")

    def test_unhashable_id(self):
        plan = valid_nine()
        host, (g1, g2) = plan["dessert"][0]
        plan["dessert"][0] = (host, ([g1], g2))
        self.assertReported(plan, "must be a team id")

    def test_course_that_is_not_a_list(self):
        plan = valid_nine()
        plan["starter"] = 5
        self.assertReported(plan, "starter: must be a list of tables")

    def test_course_that_is_a_dict(self):
        plan = valid_nine()
        plan["starter"] = {"host": 1}
        self.assertReported(plan, "starter: must be a list of tables")

    def test_team_list_with_strings(self):
        self.assertReported(valid_nine(), "not team ids", teams=[str(t) for t in NINE])

    def test_team_list_not_iterable(self):
        self.assertReported(valid_nine(), "must be a list of team ids", teams=5)

    def test_json_style_lists_still_valid(self):
        # JSON has no tuples: [host, [guest, guest]] must work the same as tuples.
        plan = {c: [[h, list(g)] for h, g in tables] for c, tables in valid_nine().items()}
        self.assertEqual(check_plan(NINE, plan), [])


class FallbackIteratorTests(SimpleTestCase):
    def test_accepts_an_iterator(self):
        self.assertEqual(fallback_plan(iter(NINE)), fallback_plan(NINE))
