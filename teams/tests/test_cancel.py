"""#15 Cancel before the matching: either partner cancels until sign-ups close; the first waitlisted team moves up."""

from datetime import timedelta
from unittest import mock

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from teams.models import Team
from teams.services import cancel_refusal, promote_waitlist

from .helpers import make_dinner, make_user


def team(dinner, creator, status=Team.Status.REGISTERED, partner=None, **kw):
    return Team.objects.create(dinner=dinner, creator=creator, partner=partner, address="1 Elm St", status=status, **kw)


class CancelViewTests(TestCase):
    def setUp(self):
        self.dinner = make_dinner(team_cap=1)
        self.ann = make_user("ann@example.com")
        self.bea = make_user("bea@example.com")
        self.team = team(self.dinner, self.ann, partner=self.bea)
        self.url = reverse("teams:cancel", args=[self.team.pk])

    def test_url(self):
        self.assertEqual(self.url, f"/teams/{self.team.pk}/cancel/")

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"/login/?next={self.url}", fetch_redirect_response=False)

    def test_get_shows_confirmation_and_changes_nothing(self):
        self.client.force_login(self.ann)
        response = self.client.get(self.url)
        self.assertContains(response, "Cancel our sign-up?")
        self.assertContains(response, 'id="confirm-cancel"')
        self.team.refresh_from_db()
        self.assertEqual(self.team.status, Team.Status.REGISTERED)

    def test_creator_can_cancel(self):
        self.client.force_login(self.ann)
        response = self.client.post(self.url)
        self.assertRedirects(response, reverse("dinners:detail", args=[self.dinner.pk]), fetch_redirect_response=False)
        self.team.refresh_from_db()
        self.assertEqual(self.team.status, Team.Status.CANCELLED)
        self.assertContains(self.client.get(response["Location"]), "sign-up for Test Feast is cancelled")

    def test_partner_can_cancel(self):
        self.client.force_login(self.bea)
        self.client.post(self.url)
        self.team.refresh_from_db()
        self.assertEqual(self.team.status, Team.Status.CANCELLED)

    def test_outsider_gets_404_even_admin(self):
        for user in (make_user("cy@example.com"), make_user("boss@example.com", is_staff=True)):
            self.client.force_login(user)
            self.assertEqual(self.client.post(self.url).status_code, 404)
        self.team.refresh_from_db()
        self.assertEqual(self.team.status, Team.Status.REGISTERED)

    def test_refused_after_deadline(self):
        self.client.force_login(self.ann)
        later = self.dinner.signup_deadline + timedelta(minutes=1)
        with mock.patch("django.utils.timezone.now", return_value=later):
            response = self.client.post(self.url, follow=True)
        self.assertContains(response, "Sign-ups for this dinner are closed")
        self.team.refresh_from_db()
        self.assertEqual(self.team.status, Team.Status.REGISTERED)

    def test_allowed_just_before_deadline(self):
        self.client.force_login(self.ann)
        just_before = self.dinner.signup_deadline - timedelta(seconds=1)
        with mock.patch("django.utils.timezone.now", return_value=just_before):
            self.client.post(self.url)
        self.team.refresh_from_db()
        self.assertEqual(self.team.status, Team.Status.CANCELLED)

    def test_cancelling_twice_is_refused_politely(self):
        self.client.force_login(self.ann)
        self.client.post(self.url)
        response = self.client.post(self.url, follow=True)
        self.assertContains(response, "already cancelled")

    def test_csrf_required(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.ann)
        self.assertEqual(client.post(self.url).status_code, 403)
        self.team.refresh_from_db()
        self.assertEqual(self.team.status, Team.Status.REGISTERED)

    def test_only_get_and_post(self):
        self.client.force_login(self.ann)
        self.assertEqual(self.client.put(self.url).status_code, 405)

    def test_team_page_shows_cancel_link_only_while_allowed(self):
        self.client.force_login(self.ann)
        detail = reverse("teams:detail", args=[self.team.pk])
        self.assertContains(self.client.get(detail), f'href="{self.url}"')
        self.client.post(self.url)
        self.assertNotContains(self.client.get(detail), f'href="{self.url}"')

    def test_no_cancel_link_after_deadline(self):
        self.client.force_login(self.ann)
        later = self.dinner.signup_deadline + timedelta(minutes=1)
        with mock.patch("django.utils.timezone.now", return_value=later):
            page = self.client.get(reverse("teams:detail", args=[self.team.pk]))
        self.assertNotContains(page, f'href="{self.url}"')

    def test_creator_can_sign_up_again_after_cancelling(self):
        dinner = make_dinner("Roomy", team_cap=5)
        own = team(dinner, self.ann)
        self.client.force_login(self.ann)
        self.client.post(reverse("teams:cancel", args=[own.pk]))
        response = self.client.post(
            reverse("teams:signup", args=[dinner.pk]),
            {"address": "2 Oak St", "preferred_course": "main"},
        )
        new = Team.objects.exclude(pk=own.pk).get(dinner=dinner, creator=self.ann)
        self.assertRedirects(response, reverse("teams:detail", args=[new.pk]), fetch_redirect_response=False)
        self.assertEqual(new.status, Team.Status.REGISTERED)


class WaitlistMovesUpTests(TestCase):
    def setUp(self):
        self.dinner = make_dinner(team_cap=1)
        self.ann = make_user("ann@example.com")
        self.registered = team(self.dinner, self.ann)
        now = timezone.now()
        self.first = team(self.dinner, make_user("w1@example.com"), Team.Status.WAITLISTED)
        self.second = team(self.dinner, make_user("w2@example.com"), Team.Status.WAITLISTED)
        Team.objects.filter(pk=self.first.pk).update(created_at=now - timedelta(hours=2))
        Team.objects.filter(pk=self.second.pk).update(created_at=now - timedelta(hours=1))

    def test_first_waitlisted_team_moves_up_when_registered_team_cancels(self):
        self.client.force_login(self.ann)
        self.client.post(reverse("teams:cancel", args=[self.registered.pk]))
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual(self.first.status, Team.Status.REGISTERED)
        self.assertEqual(self.second.status, Team.Status.WAITLISTED)

    def test_promoted_team_sees_it_on_its_page(self):
        self.client.force_login(self.ann)
        self.client.post(reverse("teams:cancel", args=[self.registered.pk]))
        self.client.force_login(self.first.creator)
        page = self.client.get(reverse("teams:detail", args=[self.first.pk]))
        self.assertContains(page, "Registered")
        self.assertNotContains(page, 'id="waitlist"')

    def test_remaining_waitlist_positions_move_up(self):
        self.client.force_login(self.ann)
        self.client.post(reverse("teams:cancel", args=[self.registered.pk]))
        self.client.force_login(self.second.creator)
        page = self.client.get(reverse("teams:detail", args=[self.second.pk]))
        self.assertContains(page, "<strong>Waitlist position:</strong> 1.")

    def test_waitlisted_team_cancelling_promotes_nobody(self):
        self.client.force_login(self.first.creator)
        self.client.post(reverse("teams:cancel", args=[self.first.pk]))
        self.second.refresh_from_db()
        self.assertEqual(self.second.status, Team.Status.WAITLISTED)
        self.registered.refresh_from_db()
        self.assertEqual(self.registered.status, Team.Status.REGISTERED)


class ServiceTests(TestCase):
    def test_promote_waitlist_fills_all_free_spots_in_order(self):
        dinner = make_dinner(team_cap=3)
        team(dinner, make_user("r@example.com"))
        waiting = [team(dinner, make_user(f"w{i}@example.com"), Team.Status.WAITLISTED) for i in range(3)]
        promoted = promote_waitlist(dinner)
        self.assertEqual([t.pk for t in promoted], [waiting[0].pk, waiting[1].pk])
        self.assertEqual(Team.objects.get(pk=waiting[2].pk).status, Team.Status.WAITLISTED)

    def test_promote_waitlist_does_nothing_when_full(self):
        dinner = make_dinner(team_cap=1)
        team(dinner, make_user("r@example.com"))
        team(dinner, make_user("w@example.com"), Team.Status.WAITLISTED)
        self.assertEqual(promote_waitlist(dinner), [])

    def test_cancel_refusal_messages(self):
        dinner = make_dinner()
        ann, bea = make_user("ann@example.com"), make_user("bea@example.com")
        t = team(dinner, ann)
        self.assertIsNone(cancel_refusal(ann, t))
        self.assertIn("Only the two members", cancel_refusal(bea, t))
        t.status = Team.Status.CANCELLED
        self.assertIn("already cancelled", cancel_refusal(ann, t))
