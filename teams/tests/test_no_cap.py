"""Issue #81: the team cap is optional. Empty means no limit, so nobody is ever waitlisted."""

from django.test import TestCase
from django.urls import reverse

from matching.models import MatchPlan
from teams.models import Team
from teams.services import (
    assign_status,
    is_full,
    promote_after_cap_change,
    promote_waitlist,
    waitlist_position,
)

from .helpers import make_dinner, make_user
from .test_waitlist import FORM, new_team, sign_up


class NoCapStatusTests(TestCase):
    def test_nobody_is_waitlisted_without_a_cap(self):
        dinner = make_dinner(team_cap=None)
        statuses = {new_team(dinner, f"u{i}@example.com").status for i in range(25)}
        self.assertEqual(statuses, {Team.Status.REGISTERED})

    def test_is_never_full_without_a_cap(self):
        dinner = make_dinner(team_cap=None)
        for i in range(5):
            new_team(dinner, f"u{i}@example.com")
        self.assertFalse(is_full(dinner))

    def test_assign_status_for_a_saved_team(self):
        dinner = make_dinner(team_cap=None)
        team = new_team(dinner, "a@example.com")
        self.assertEqual(assign_status(team), Team.Status.REGISTERED)


class NoCapPagesTests(TestCase):
    def setUp(self):
        self.dinner = make_dinner(team_cap=None)

    def test_dinner_page_says_there_is_no_limit(self):
        response = self.client.get(reverse("dinners:detail", args=[self.dinner.pk]))
        self.assertContains(response, "No limit on the number of teams")
        self.assertNotContains(response, "Up to")

    def test_signup_page_has_no_full_notice_and_signup_registers(self):
        for i in range(3):
            new_team(self.dinner, f"u{i}@example.com")
        user = make_user("new@example.com")
        self.client.force_login(user)
        self.assertNotContains(self.client.get(reverse("teams:signup", args=[self.dinner.pk])), "full-notice")
        response = sign_up(self.client, user, self.dinner)
        team = Team.objects.get(creator=user)
        self.assertRedirects(response, reverse("teams:detail", args=[team.pk]))
        self.assertEqual(team.status, Team.Status.REGISTERED)

    def test_team_page_renders_a_team_left_waitlisted_by_an_old_cap(self):
        # A team waitlisted before the cap was cleared (and not yet promoted) must not break the page.
        team = Team.objects.create(
            dinner=self.dinner, creator=make_user("w@example.com"), address="x", status=Team.Status.WAITLISTED
        )
        self.client.force_login(team.creator)
        response = self.client.get(reverse("teams:detail", args=[team.pk]))
        self.assertContains(response, "The dinner is full, so")


class CapChangeTests(TestCase):
    def waitlisted(self, dinner, n):
        return [
            Team.objects.create(
                dinner=dinner, creator=make_user(f"w{i}@example.com"), address="x", status=Team.Status.WAITLISTED
            )
            for i in range(n)
        ]

    def setUp(self):
        self.dinner = make_dinner(team_cap=2)
        for i in range(2):
            new_team(self.dinner, f"r{i}@example.com")
        self.waiting = self.waitlisted(self.dinner, 3)

    def status_of(self, team):
        team.refresh_from_db()
        return team.status

    def test_raising_the_cap_promotes_in_sign_up_order(self):
        self.dinner.team_cap = 4
        self.dinner.save()
        promoted = promote_after_cap_change(self.dinner)
        self.assertEqual(promoted, self.waiting[:2])
        self.assertEqual(self.status_of(self.waiting[0]), Team.Status.REGISTERED)
        self.assertEqual(self.status_of(self.waiting[1]), Team.Status.REGISTERED)
        self.assertEqual(self.status_of(self.waiting[2]), Team.Status.WAITLISTED)
        self.assertEqual(waitlist_position(self.waiting[2]), 1)

    def test_clearing_the_cap_promotes_everyone(self):
        self.dinner.team_cap = None
        self.dinner.save()
        self.assertEqual(len(promote_after_cap_change(self.dinner)), 3)
        self.assertFalse(Team.objects.filter(dinner=self.dinner, status=Team.Status.WAITLISTED).exists())

    def test_lowering_the_cap_never_demotes_registered_teams(self):
        self.dinner.team_cap = 1
        self.dinner.save()
        self.assertEqual(promote_after_cap_change(self.dinner), [])
        self.assertEqual(Team.objects.filter(dinner=self.dinner, status=Team.Status.REGISTERED).count(), 2)
        # ...and the lower cap still decides who gets in from now on.
        self.assertEqual(new_team(self.dinner, "late@example.com").status, Team.Status.WAITLISTED)

    def test_nothing_moves_once_the_plan_is_published(self):
        MatchPlan.objects.create(dinner=self.dinner, status=MatchPlan.Status.PUBLISHED, source=MatchPlan.Source.FALLBACK)
        self.dinner.team_cap = None
        self.dinner.save()
        self.assertEqual(promote_after_cap_change(self.dinner), [])
        self.assertEqual(self.status_of(self.waiting[0]), Team.Status.WAITLISTED)

    def test_promote_waitlist_without_a_cap_promotes_all(self):
        self.dinner.team_cap = None
        self.assertEqual(len(promote_waitlist(self.dinner)), 3)


class AdminCapTests(TestCase):
    def test_admin_raising_the_cap_promotes_the_waitlist_and_empty_cap_is_allowed(self):
        dinner = make_dinner(team_cap=1)
        new_team(dinner, "a@example.com")
        waiting = new_team(dinner, "b@example.com")
        self.assertEqual(waiting.status, Team.Status.WAITLISTED)
        admin = make_user("admin@example.com", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        data = {
            "title": dinner.title,
            "theme": dinner.theme,
            "date": dinner.date.isoformat(),
            "starter_time": "18:00:00",
            "main_time": "19:30:00",
            "dessert_time": "21:00:00",
            "after_party_name": "Bar",
            "after_party_address": "1 Test Street",
            "team_cap": "",
            "signup_deadline_0": dinner.signup_deadline.astimezone().date().isoformat(),
            "signup_deadline_1": dinner.signup_deadline.astimezone().strftime("%H:%M:%S"),
        }
        response = self.client.post(reverse("admin:dinners_dinner_change", args=[dinner.pk]), data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["adminform"].form.errors)
        dinner.refresh_from_db()
        waiting.refresh_from_db()
        self.assertIsNone(dinner.team_cap)
        self.assertEqual(waiting.status, Team.Status.REGISTERED)
