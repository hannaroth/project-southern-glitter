"""Issue #82: the vibe check slider at sign-up, stored on the team and changeable until sign-ups close."""

from datetime import timedelta

from django.db import connection
from django.test import TestCase
from django.urls import reverse

from teams.forms import TeamSignupForm, VibeForm
from teams.models import VIBE_HIGH_LABEL, VIBE_LOW_LABEL, Team

from .helpers import make_dinner, make_user

VALID = {"address": "12 Elm St, New Haven, CT", "preferred_course": "main"}


def make_team(dinner, creator, partner=None, **kw):
    return Team.objects.create(dinner=dinner, creator=creator, partner=partner, address="1 Elm St", **kw)


class SignupVibeTests(TestCase):
    def setUp(self):
        self.dinner = make_dinner()
        self.url = reverse("teams:signup", args=[self.dinner.pk])
        self.client.force_login(make_user("ann@example.com"))

    def test_form_shows_an_accessible_slider_with_both_end_labels(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('type="range"', html)
        self.assertIn('min="1"', html)
        self.assertIn('max="5"', html)
        self.assertIn('<label for="id_vibe">Vibe check:</label>', html)
        self.assertIn(VIBE_LOW_LABEL, html)
        self.assertIn(VIBE_HIGH_LABEL, html)
        self.assertIn('aria-describedby="id_vibe_low id_vibe_high"', html)
        self.assertIn('id="id_vibe_low"', html)
        self.assertIn('id="id_vibe_high"', html)
        self.assertNotIn("<script", html.split("Vibe check")[1].split("Sign up our team")[0])

    def test_vibe_is_saved(self):
        self.client.post(self.url, {**VALID, "vibe": "5"})
        self.assertEqual(Team.objects.get().vibe, 5)

    def test_missing_or_empty_vibe_gets_the_default(self):
        self.client.post(self.url, VALID)
        self.assertEqual(Team.objects.get().vibe, 3)
        Team.objects.all().delete()
        self.client.post(self.url, {**VALID, "vibe": ""})
        self.assertEqual(Team.objects.get().vibe, 3)

    def test_out_of_range_or_not_a_number_is_refused(self):
        for bad in ("0", "6", "-1", "abc", "2.5"):
            with self.subTest(bad=bad):
                response = self.client.post(self.url, {**VALID, "vibe": bad})
                self.assertEqual(response.status_code, 200)
                self.assertFalse(Team.objects.exists())

    def test_every_value_from_1_to_5_is_accepted(self):
        for value in range(1, 6):
            self.assertTrue(TeamSignupForm({**VALID, "vibe": str(value)}).is_valid())


class VibeModelTests(TestCase):
    def test_default_is_3(self):
        team = make_team(make_dinner(), make_user("a@example.com"))
        team.refresh_from_db()
        self.assertEqual(team.vibe, 3)

    def test_model_validation_refuses_out_of_range(self):
        from django.core.exceptions import ValidationError

        team = make_team(make_dinner(), make_user("a@example.com"))
        for bad in (0, 6):
            team.vibe = bad
            with self.assertRaises(ValidationError):
                team.full_clean()
        for good in (1, 5):
            team.vibe = good
            team.full_clean()

    def test_database_default_covers_inserts_from_old_code(self):
        dinner, user = make_dinner(), make_user("a@example.com")
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO teams_team (dinner_id, creator_id, address, dietary_restrictions, dietary_notes,"
                " preferred_course, invite_token, status, created_at) VALUES (%s, %s, 'x', '[]', '',"
                " 'main', 'old-code-token', 'registered', now())",
                [dinner.pk, user.pk],
            )
        self.assertEqual(Team.objects.get(invite_token="old-code-token").vibe, 3)


class ChangeVibeTests(TestCase):
    def setUp(self):
        self.dinner = make_dinner()
        self.ann = make_user("ann@example.com")
        self.bea = make_user("bea@example.com")
        self.cy = make_user("cy@example.com")
        self.team = make_team(self.dinner, self.ann, self.bea)
        self.url = reverse("teams:vibe", args=[self.team.pk])
        self.detail = reverse("teams:detail", args=[self.team.pk])

    def vibe(self):
        self.team.refresh_from_db()
        return self.team.vibe

    def test_url(self):
        self.assertEqual(self.url, f"/teams/{self.team.pk}/vibe/")

    def test_creator_and_partner_can_change_it(self):
        for user, value in ((self.ann, 1), (self.bea, 5)):
            self.client.force_login(user)
            response = self.client.post(self.url, {"vibe": str(value)})
            self.assertRedirects(response, self.detail, fetch_redirect_response=False)
            self.assertEqual(self.vibe(), value)

    def test_team_page_shows_the_form_and_the_value(self):
        self.client.force_login(self.ann)
        html = self.client.get(self.detail).content.decode()
        self.assertIn('id="vibe-form"', html)
        self.assertIn(f'action="{self.url}"', html)
        self.assertIn("csrfmiddlewaretoken", html)
        self.assertIn(VIBE_LOW_LABEL, html)

    def test_out_of_range_missing_and_garbage_change_nothing(self):
        self.client.force_login(self.ann)
        for data in ({"vibe": "0"}, {"vibe": "6"}, {"vibe": "x"}, {}):
            with self.subTest(data=data):
                response = self.client.post(self.url, data, follow=True)
                self.assertContains(response, "whole number from 1 to 5")
                self.assertEqual(self.vibe(), 3)

    def test_get_is_not_allowed(self):
        self.client.force_login(self.ann)
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_after_the_deadline_it_is_refused_on_the_server(self):
        closed = make_dinner(title="Closed", deadline_in=-timedelta(minutes=1))
        team = make_team(closed, self.ann, self.bea)
        self.client.force_login(self.ann)
        detail = reverse("teams:detail", args=[team.pk])
        self.assertNotContains(self.client.get(detail), 'id="vibe-form"')
        response = self.client.post(reverse("teams:vibe", args=[team.pk]), {"vibe": "5"}, follow=True)
        self.assertContains(response, "can no longer be changed")
        team.refresh_from_db()
        self.assertEqual(team.vibe, 3)

    def test_cancelled_team_is_refused(self):
        self.team.status = Team.Status.CANCELLED
        self.team.save()
        self.client.force_login(self.ann)
        self.assertNotContains(self.client.get(self.detail), 'id="vibe-form"')
        response = self.client.post(self.url, {"vibe": "5"}, follow=True)
        self.assertContains(response, "has cancelled")
        self.assertEqual(self.vibe(), 3)

    def test_outsider_gets_404_and_nothing_changes(self):
        self.client.force_login(self.cy)
        self.assertEqual(self.client.post(self.url, {"vibe": "5"}).status_code, 404)
        self.assertEqual(self.vibe(), 3)

    def test_staff_who_is_not_a_member_cannot_change_it(self):
        self.client.force_login(make_user("admin@example.com", is_staff=True))
        self.assertEqual(self.client.post(self.url, {"vibe": "5"}).status_code, 404)
        self.assertEqual(self.vibe(), 3)

    def test_anonymous_goes_to_login(self):
        response = self.client.post(self.url, {"vibe": "5"})
        self.assertRedirects(response, f"/login/?next={self.url}", fetch_redirect_response=False)
        self.assertEqual(self.vibe(), 3)

    def test_csrf_is_enforced(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.ann)
        self.assertEqual(client.post(self.url, {"vibe": "5"}).status_code, 403)
        self.assertEqual(self.vibe(), 3)

    def test_vibe_form_requires_a_value(self):
        self.assertFalse(VibeForm({}, instance=self.team).is_valid())
