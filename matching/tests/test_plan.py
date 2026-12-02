"""Plan storage and the admin's make / review / publish flow (#17, contract 5.2)."""

from datetime import timedelta
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from matching.models import MatchPlan, Stop, save_plan
from matching.rules import COURSES, check_plan, fallback_plan
from matching.services import (
    PlanError,
    make_plan,
    matched_teams,
    publish_plan,
    team_name,
)
from recipes.openrouter import MissingAPIKey
from teams.models import Team
from teams.tests.helpers import make_dinner, make_user

_counter = 0


def make_team(dinner, *, complete=True, status=Team.Status.REGISTERED, course="no_preference"):
    global _counter
    _counter += 1
    creator = make_user(f"host{_counter}@example.com", first_name=f"Host{_counter}")
    partner = make_user(f"partner{_counter}@example.com", first_name=f"Partner{_counter}") if complete else None
    return Team.objects.create(
        dinner=dinner,
        creator=creator,
        partner=partner,
        address=f"{_counter} Test Street",
        preferred_course=course,
        status=status,
    )


def make_teams(dinner, n, **kw):
    return [make_team(dinner, **kw) for _ in range(n)]


def ids(teams):
    return [team.pk for team in teams]


class NoAITestCase(TestCase):
    """Tests never call OpenRouter: the AI is "unavailable" unless a test patches it."""

    def setUp(self):
        patcher = patch("matching.ai.chat_json", side_effect=MissingAPIKey("not in tests"))
        self.chat_json = patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()


class MatchedTeamsTests(TestCase):
    def test_only_registered_complete_teams(self):
        dinner = make_dinner(team_cap=20)
        good = make_teams(dinner, 3)
        make_team(dinner, complete=False)
        make_team(dinner, status=Team.Status.WAITLISTED)
        make_team(dinner, status=Team.Status.CANCELLED)
        make_team(make_dinner("Other dinner"))
        self.assertEqual(sorted(matched_teams(dinner).values_list("pk", flat=True)), sorted(ids(good)))


class SavePlanTests(TestCase):
    def setUp(self):
        self.dinner = make_dinner(team_cap=12)
        self.teams = make_teams(self.dinner, 9)
        self.plan = fallback_plan(ids(self.teams))

    def test_stores_a_valid_plan_as_draft(self):
        match_plan = save_plan(self.dinner, self.plan, "fallback", "why")
        self.assertEqual(match_plan.status, MatchPlan.Status.DRAFT)
        self.assertEqual(match_plan.source, MatchPlan.Source.FALLBACK)
        self.assertEqual(match_plan.notes, "why")
        self.assertIsNone(match_plan.published_at)
        self.assertIsNotNone(match_plan.created_at)
        self.assertEqual(match_plan.stops.count(), 9)
        for stop in match_plan.stops.all():
            self.assertIn(stop.course, COURSES)
            self.assertEqual(stop.guest_teams.count(), 2)
        self.assertEqual(check_plan(ids(self.teams), match_plan.as_plan()), [])
        stored = match_plan.as_plan()
        for course in COURSES:
            expected = sorted((host, tuple(sorted(guests))) for host, guests in self.plan[course])
            self.assertEqual(sorted(stored[course]), expected)

    def test_ai_source_and_default_notes(self):
        match_plan = save_plan(self.dinner, self.plan, "ai")
        self.assertEqual(match_plan.source, "ai")
        self.assertEqual(match_plan.notes, "")

    def test_rejects_a_plan_that_breaks_a_rule(self):
        broken = {course: list(tables) for course, tables in self.plan.items()}
        host, guests = broken["main"][0]
        broken["main"][0] = (host, (guests[0], guests[0]))
        with self.assertRaises(ValueError):
            save_plan(self.dinner, broken, "fallback")
        self.assertFalse(MatchPlan.objects.exists())
        self.assertFalse(Stop.objects.exists())

    def test_rejects_a_plan_with_a_missing_course(self):
        broken = dict(self.plan)
        del broken["dessert"]
        with self.assertRaises(ValueError):
            save_plan(self.dinner, broken, "fallback")
        self.assertFalse(MatchPlan.objects.exists())

    def test_rejects_a_plan_with_a_team_that_isnt_matched(self):
        self.teams[0].status = Team.Status.CANCELLED
        self.teams[0].save()
        with self.assertRaises(ValueError):
            save_plan(self.dinner, self.plan, "fallback")
        self.assertFalse(MatchPlan.objects.exists())

    def test_rejects_unknown_source(self):
        with self.assertRaises(ValueError):
            save_plan(self.dinner, self.plan, "magic")

    def test_at_most_one_published_plan_per_dinner_in_the_database(self):
        first = save_plan(self.dinner, self.plan, "fallback")
        second = save_plan(self.dinner, self.plan, "fallback")
        MatchPlan.objects.filter(pk=first.pk).update(status="published", published_at=timezone.now())
        with self.assertRaises(IntegrityError), transaction.atomic():
            MatchPlan.objects.filter(pk=second.pk).update(status="published", published_at=timezone.now())
        # Another dinner may have its own published plan.
        other = make_dinner("Other dinner")
        other_teams = make_teams(other, 9)
        third = save_plan(other, fallback_plan(ids(other_teams)), "fallback")
        MatchPlan.objects.filter(pk=third.pk).update(status="published")


class FlowTests(NoAITestCase):
    def setUp(self):
        super().setUp()
        self.dinner = make_dinner(team_cap=12)
        self.teams = make_teams(self.dinner, 9)

    def test_make_plan_uses_fallback_with_preferences(self):
        Team.objects.filter(pk=self.teams[8].pk).update(preferred_course="starter")
        match_plan = make_plan(self.dinner)
        self.assertEqual(match_plan.source, "fallback")
        self.assertIn("fixed rotation", match_plan.notes)
        starter_hosts = set(match_plan.stops.filter(course="starter").values_list("host_team_id", flat=True))
        self.assertIn(self.teams[8].pk, starter_hosts)

    def test_make_plan_goes_through_one_swappable_function(self):
        plan = fallback_plan(ids(self.teams))
        with patch("matching.services.propose", return_value=(plan, "ai", "")) as propose:
            match_plan = make_plan(self.dinner)
        propose.assert_called_once_with(self.dinner)
        self.assertEqual(match_plan.source, "ai")

    def test_make_plan_uses_the_ai_plan_when_it_is_valid(self):
        # The AI sees team numbers 1..9 in id order; reply with the rotation in those numbers.
        reply = {
            course: [[host, list(guests)] for host, guests in tables]
            for course, tables in fallback_plan(list(range(1, 10))).items()
        }
        self.chat_json.side_effect = None
        self.chat_json.return_value = reply
        match_plan = make_plan(self.dinner)
        self.chat_json.assert_called_once()
        self.assertEqual(match_plan.source, "ai")
        self.assertEqual(check_plan(ids(self.teams), match_plan.as_plan()), [])

    def test_make_plan_falls_back_when_the_ai_is_unavailable(self):
        match_plan = make_plan(self.dinner)
        self.chat_json.assert_called_once()
        self.assertEqual(match_plan.source, "fallback")
        self.assertIn("unavailable", match_plan.notes)

    def test_published_plan_is_refused_before_asking_the_ai(self):
        make_plan(self.dinner)
        publish_plan(self.dinner)
        with patch("matching.services.propose") as propose:
            with self.assertRaises(PlanError):
                make_plan(self.dinner)
        propose.assert_not_called()

    def test_plan_published_while_the_ai_was_thinking_is_kept(self):
        make_plan(self.dinner)
        plan = fallback_plan(ids(self.teams))

        def publish_meanwhile(dinner):
            publish_plan(dinner)
            return plan, "ai", ""

        with patch("matching.services.propose", side_effect=publish_meanwhile):
            with self.assertRaises(PlanError):
                make_plan(self.dinner)
        self.assertEqual(MatchPlan.objects.filter(dinner=self.dinner).count(), 1)
        self.assertEqual(MatchPlan.objects.get(dinner=self.dinner).status, "published")

    def test_make_plan_refuses_an_invalid_proposal(self):
        with patch("matching.services.propose", return_value=({"starter": []}, "ai", "")):
            with self.assertRaises(PlanError):
                make_plan(self.dinner)
        self.assertFalse(MatchPlan.objects.exists())

    def test_new_plan_replaces_only_the_draft(self):
        first = make_plan(self.dinner)
        second = make_plan(self.dinner)
        self.assertFalse(MatchPlan.objects.filter(pk=first.pk).exists())
        self.assertEqual(list(MatchPlan.objects.filter(dinner=self.dinner)), [second])

    def test_failed_new_plan_keeps_the_old_draft(self):
        first = make_plan(self.dinner)
        with patch("matching.services.propose", return_value=({}, "ai", "")):
            with self.assertRaises(PlanError):
                make_plan(self.dinner)
        self.assertTrue(MatchPlan.objects.filter(pk=first.pk).exists())

    def test_other_dinners_drafts_are_untouched(self):
        other = make_dinner("Other dinner")
        make_teams(other, 9)
        other_draft = make_plan(other)
        make_plan(self.dinner)
        make_plan(self.dinner)
        self.assertTrue(MatchPlan.objects.filter(pk=other_draft.pk).exists())

    def test_publish_sets_status_and_time(self):
        make_plan(self.dinner)
        published = publish_plan(self.dinner)
        self.assertEqual(published.status, "published")
        self.assertIsNotNone(published.published_at)

    def test_no_new_plan_or_second_publish_after_publishing(self):
        make_plan(self.dinner)
        published = publish_plan(self.dinner)
        with self.assertRaises(PlanError):
            make_plan(self.dinner)
        with self.assertRaises(PlanError):
            publish_plan(self.dinner)
        self.assertEqual(list(MatchPlan.objects.filter(dinner=self.dinner)), [published])

    def test_publish_without_draft(self):
        with self.assertRaises(PlanError):
            publish_plan(self.dinner)

    def test_publish_refused_when_teams_changed(self):
        make_plan(self.dinner)
        Team.objects.filter(pk=self.teams[0].pk).update(status=Team.Status.CANCELLED)
        with self.assertRaises(PlanError):
            publish_plan(self.dinner)
        self.assertFalse(MatchPlan.objects.filter(status="published").exists())

    def test_team_count_problem_raises_plan_error(self):
        make_team(self.dinner)
        with self.assertRaises(PlanError) as ctx:
            make_plan(self.dinner)
        self.assertIn("multiple of 3", str(ctx.exception))

    def test_team_name(self):
        team = self.teams[0]
        self.assertEqual(team_name(team), f"{team.creator.first_name} & {team.partner.first_name}")


class PlanPageTests(NoAITestCase):
    def setUp(self):
        super().setUp()
        self.dinner = make_dinner(team_cap=12, deadline_in=timedelta(days=-1))
        self.teams = make_teams(self.dinner, 9)
        self.url = f"/dinners/{self.dinner.pk}/plan/"
        self.admin = make_user("boss@example.com", is_staff=True)
        self.member = make_user("someone@example.com")

    def login_admin(self):
        self.client.force_login(self.admin)

    def test_url_name(self):
        self.assertEqual(reverse("matching:plan", args=[self.dinner.pk]), self.url)

    def test_anonymous_gets_403(self):
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"action": "make"}).status_code, 403)
        self.assertFalse(MatchPlan.objects.exists())

    def test_participant_gets_403(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"action": "make"}).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"action": "publish"}).status_code, 403)
        self.assertFalse(MatchPlan.objects.exists())

    def test_team_member_who_is_not_staff_gets_403(self):
        self.client.force_login(self.teams[0].creator)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_unknown_dinner_is_404_for_staff(self):
        self.login_admin()
        self.assertEqual(self.client.get("/dinners/999999/plan/").status_code, 404)

    def test_shows_count_of_complete_registered_teams(self):
        make_team(self.dinner, complete=False)
        make_team(self.dinner, status=Team.Status.WAITLISTED)
        self.login_admin()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["team_count"], 9)
        self.assertContains(response, "Complete registered teams:</strong> 9")
        self.assertNotContains(response, 'id="count-problem"')
        self.assertContains(response, "Make plan")
        self.assertContains(response, "No plan yet")

    def test_message_when_not_a_multiple_of_3(self):
        make_team(self.dinner)
        self.login_admin()
        response = self.client.get(self.url)
        self.assertContains(response, 'id="count-problem"')
        self.assertContains(response, "must be a multiple of 3; there are 10")

    def test_message_when_fewer_than_9(self):
        dinner = make_dinner("Small dinner")
        make_teams(dinner, 6)
        self.login_admin()
        response = self.client.get(f"/dinners/{dinner.pk}/plan/")
        self.assertContains(response, "at least 9 complete teams; there are 6")

    def test_make_plan_with_wrong_count_shows_message_and_stores_nothing(self):
        make_team(self.dinner)
        self.login_admin()
        response = self.client.post(self.url, {"action": "make"}, follow=True)
        self.assertContains(response, "multiple of 3")
        self.assertFalse(MatchPlan.objects.exists())

    def test_make_plan_needs_csrf(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(self.url, {"action": "make"}).status_code, 403)
        self.assertFalse(MatchPlan.objects.exists())
        page = client.get(self.url)
        self.assertContains(page, "csrfmiddlewaretoken")

    def test_make_plan_shows_draft_table_by_table(self):
        self.login_admin()
        response = self.client.post(self.url, {"action": "make"})
        self.assertRedirects(response, self.url)
        match_plan = MatchPlan.objects.get()
        self.assertEqual(match_plan.status, "draft")
        response = self.client.get(self.url)
        self.assertContains(response, "Draft plan")
        self.assertContains(response, "Fallback rotation")
        for heading in ("Starter", "Main", "Dessert"):
            self.assertContains(response, f"<h3>{heading}</h3>", html=True)
        for team in self.teams:
            self.assertContains(response, escape(team_name(team)))
        courses = response.context["courses"]
        self.assertEqual([len(course["tables"]) for course in courses], [3, 3, 3])
        for course in courses:
            for table in course["tables"]:
                self.assertEqual(len(table["guests"]), 2)
        self.assertContains(response, 'value="publish"')
        self.assertContains(response, "Make a new plan")

    def test_ai_source_is_shown(self):
        save_plan(self.dinner, fallback_plan(ids(self.teams)), "ai")
        self.login_admin()
        self.assertContains(self.client.get(self.url), "AI proposal")

    def test_making_a_new_plan_replaces_the_draft(self):
        self.login_admin()
        self.client.post(self.url, {"action": "make"})
        first = MatchPlan.objects.get()
        self.client.post(self.url, {"action": "make"})
        self.assertEqual(MatchPlan.objects.count(), 1)
        self.assertNotEqual(MatchPlan.objects.get().pk, first.pk)

    def test_publish_makes_the_plan_read_only(self):
        self.login_admin()
        self.client.post(self.url, {"action": "make"})
        response = self.client.post(self.url, {"action": "publish"}, follow=True)
        self.assertContains(response, "Published plan")
        self.assertContains(response, "read-only")
        self.assertNotContains(response, 'value="make"')
        self.assertNotContains(response, 'value="publish"')
        published = MatchPlan.objects.get()
        self.assertEqual(published.status, "published")
        self.assertIsNotNone(published.published_at)
        stops_before = list(Stop.objects.values_list("pk", "course", "host_team_id"))

        response = self.client.post(self.url, {"action": "make"}, follow=True)
        self.assertContains(response, "already published")
        self.client.post(self.url, {"action": "publish"})
        self.assertEqual(list(MatchPlan.objects.all()), [published])
        self.assertEqual(list(Stop.objects.values_list("pk", "course", "host_team_id")), stops_before)

    def test_only_one_published_plan(self):
        self.login_admin()
        self.client.post(self.url, {"action": "make"})
        self.client.post(self.url, {"action": "publish"})
        self.client.post(self.url, {"action": "make"})
        self.client.post(self.url, {"action": "publish"})
        self.assertEqual(MatchPlan.objects.filter(dinner=self.dinner, status="published").count(), 1)

    def test_publish_without_draft_shows_message(self):
        self.login_admin()
        response = self.client.post(self.url, {"action": "publish"}, follow=True)
        self.assertContains(response, "no draft plan")
        self.assertFalse(MatchPlan.objects.exists())

    def test_unknown_action(self):
        self.login_admin()
        self.assertEqual(self.client.post(self.url, {"action": "delete"}).status_code, 400)


class MatchPlanAdminTests(NoAITestCase):
    def test_plans_listed_read_only_in_django_admin(self):
        dinner = make_dinner(team_cap=12)
        make_teams(dinner, 9)
        match_plan = make_plan(dinner)
        self.client.force_login(make_user("root@example.com", is_staff=True, is_superuser=True))
        self.assertContains(self.client.get("/admin/matching/matchplan/"), dinner.title)
        self.assertEqual(self.client.get(f"/admin/matching/matchplan/{match_plan.pk}/change/").status_code, 200)
        self.assertEqual(self.client.get("/admin/matching/matchplan/add/").status_code, 403)


class DinnerDetailLinkTests(NoAITestCase):
    def setUp(self):
        super().setUp()
        self.dinner = make_dinner()
        self.url = f"/dinners/{self.dinner.pk}/"
        self.plan_url = reverse("matching:plan", args=[self.dinner.pk])

    def test_staff_see_the_link(self):
        self.client.force_login(make_user("boss@example.com", is_staff=True))
        self.assertContains(self.client.get(self.url), f'href="{self.plan_url}"')

    def test_others_dont(self):
        self.assertNotContains(self.client.get(self.url), self.plan_url)
        self.client.force_login(make_user("someone@example.com"))
        self.assertNotContains(self.client.get(self.url), self.plan_url)
