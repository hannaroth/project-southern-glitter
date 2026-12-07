"""Organizers create and run their own dinners (#81)."""

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from dinners.models import Dinner
from matching.models import MatchPlan
from matching.tests.test_plan import NoAITestCase, make_teams
from teams.models import Team
from teams.services import can_see_address
from teams.tests.helpers import make_dinner, make_user

NEW = "/dinners/new/"


def form_data(**overrides):
    date = timezone.localdate() + timedelta(days=21)
    deadline = timezone.make_aware(timezone.datetime(date.year, date.month, date.day, 23, 59)) - timedelta(days=3)
    data = {
        "title": "Friends' Feast",
        "theme": "Comfort food",
        "date": date.isoformat(),
        "starter_time": "18:00",
        "main_time": "19:30",
        "dessert_time": "21:00",
        "after_party_name": "The Lounge",
        "after_party_address": "1 Party Street, New Haven, CT",
        "signup_deadline": timezone.localtime(deadline).strftime("%Y-%m-%dT%H:%M"),
        "team_cap": "12",
    }
    data.update(overrides)
    return data


def edit_url(dinner):
    return f"/dinners/{dinner.pk}/edit/"


def signups_url(dinner):
    return f"/dinners/{dinner.pk}/signups/"


def plan_url(dinner):
    return f"/dinners/{dinner.pk}/plan/"


class OrganizerTestCase(TestCase):
    def setUp(self):
        self.organizer = make_user("org@example.com", is_organizer=True, first_name="Olga")
        self.other = make_user("other-org@example.com", is_organizer=True, first_name="Otto")
        self.staff = make_user("staff@example.com", is_staff=True)
        self.participant = make_user("guest@example.com")
        self.mine = make_dinner("Mine")
        self.mine.organizer = self.organizer
        self.mine.save()
        self.theirs = make_dinner("Theirs")
        self.theirs.organizer = self.other
        self.theirs.save()
        self.legacy = make_dinner("Made by the team")

    def login(self, user):
        self.client.force_login(user)


class NewDinnerTests(OrganizerTestCase):
    def test_url_names(self):
        self.assertEqual(reverse("dinners:new"), NEW)
        self.assertEqual(reverse("dinners:edit", args=[self.mine.pk]), edit_url(self.mine))
        self.assertEqual(reverse("dinners:signups", args=[self.mine.pk]), signups_url(self.mine))

    def test_organizer_opens_the_page_in_the_app_design(self):
        self.login(self.organizer)
        response = self.client.get(NEW)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base.html")
        for name in ("title", "theme", "date", "starter_time", "main_time", "dessert_time",
                     "after_party_name", "after_party_address", "signup_deadline", "team_cap"):
            self.assertContains(response, f'name="{name}"')
        self.assertNotContains(response, 'name="organizer"')
        self.assertContains(response, "Leave empty for no limit")

    def test_organizer_creates_a_dinner_and_becomes_its_organizer(self):
        self.login(self.organizer)
        response = self.client.post(NEW, form_data())
        dinner = Dinner.objects.get(title="Friends' Feast")
        self.assertRedirects(response, reverse("dinners:detail", args=[dinner.pk]))
        self.assertEqual(dinner.organizer, self.organizer)
        self.assertEqual(dinner.team_cap, 12)
        self.assertEqual(dinner.after_party_name, "The Lounge")
        self.assertEqual(dinner.starter_time.strftime("%H:%M"), "18:00")
        self.assertEqual(timezone.localtime(dinner.signup_deadline).strftime("%H:%M"), "23:59")
        self.assertEqual(timezone.localtime(dinner.signup_deadline).date(), dinner.date - timedelta(days=3))

    def test_a_post_cannot_name_another_organizer(self):
        self.login(self.organizer)
        self.client.post(NEW, form_data(organizer=self.other.pk, is_organizer="on"))
        self.assertEqual(Dinner.objects.get(title="Friends' Feast").organizer, self.organizer)

    def test_empty_cap_means_no_limit(self):
        self.login(self.organizer)
        self.client.post(NEW, form_data(team_cap=""))
        self.assertIsNone(Dinner.objects.get(title="Friends' Feast").team_cap)

    def test_cap_zero_is_refused(self):
        self.login(self.organizer)
        response = self.client.post(NEW, form_data(team_cap="0"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Dinner.objects.filter(title="Friends' Feast").exists())

    def test_model_validation_is_reused(self):
        self.login(self.organizer)
        late = self.client.post(NEW, form_data(signup_deadline="2099-01-01T10:00", date="2099-01-01"))
        self.assertContains(late, "The sign-up deadline must be before the dinner date.")
        order = self.client.post(NEW, form_data(main_time="17:00"))
        self.assertContains(order, "The main course must start after the starter.")
        self.assertFalse(Dinner.objects.filter(title="Friends' Feast").exists())

    def test_required_fields(self):
        self.login(self.organizer)
        response = self.client.post(NEW, form_data(title="", after_party_address=""))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Dinner.objects.filter(theme="Comfort food").exists())

    def test_staff_may_create_too(self):
        self.login(self.staff)
        self.client.post(NEW, form_data())
        self.assertTrue(Dinner.objects.filter(title="Friends' Feast").exists())

    def test_participant_and_anonymous_get_403_and_create_nothing(self):
        for user in (None, self.participant):
            self.client.logout()
            if user:
                self.login(user)
            self.assertEqual(self.client.get(NEW).status_code, 403)
            self.assertEqual(self.client.post(NEW, form_data()).status_code, 403)
            self.assertEqual(self.client.get("/organize/").status_code, 403)
        self.assertFalse(Dinner.objects.filter(title="Friends' Feast").exists())

    def test_an_organizer_whose_role_was_removed_cannot_create(self):
        self.organizer.is_organizer = False
        self.organizer.save()
        self.login(self.organizer)
        self.assertEqual(self.client.post(NEW, form_data()).status_code, 403)

    def test_the_new_dinner_shows_up_on_the_home_page(self):
        self.login(self.organizer)
        self.client.post(NEW, form_data())
        self.assertContains(self.client.get("/"), "Friends&#x27; Feast")


class EditDinnerTests(OrganizerTestCase):
    def test_form_is_filled_with_the_dinner(self):
        self.login(self.organizer)
        response = self.client.get(edit_url(self.mine))
        self.assertContains(response, 'value="Mine"')
        self.assertContains(response, 'value="18:00"')
        self.assertContains(response, 'value="19:30"')

    def test_organizer_edits_their_dinner_and_stays_its_organizer(self):
        self.login(self.organizer)
        response = self.client.post(edit_url(self.mine), form_data(title="Renamed", organizer=self.other.pk))
        self.assertRedirects(response, reverse("dinners:detail", args=[self.mine.pk]))
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.title, "Renamed")
        self.assertEqual(self.mine.organizer, self.organizer)

    def test_staff_edit_any_dinner_without_changing_the_organizer(self):
        self.login(self.staff)
        for dinner, organizer in ((self.mine, self.organizer), (self.legacy, None)):
            self.client.post(edit_url(dinner), form_data(title=f"Edited {dinner.pk}", organizer=self.staff.pk))
            dinner.refresh_from_db()
            self.assertEqual(dinner.title, f"Edited {dinner.pk}")
            self.assertEqual(dinner.organizer, organizer)

    def test_invalid_edit_changes_nothing(self):
        self.login(self.organizer)
        response = self.client.post(edit_url(self.mine), form_data(main_time="17:00"))
        self.assertContains(response, "The main course must start after the starter.")
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.title, "Mine")

    def test_refused_for_everyone_who_does_not_run_the_dinner(self):
        cases = {
            "other organizer": (self.other, self.mine),
            "organizer, dinner made by the team": (self.organizer, self.legacy),
            "participant": (self.participant, self.mine),
            "anonymous": (None, self.mine),
        }
        for label, (user, dinner) in cases.items():
            with self.subTest(label):
                self.client.logout()
                if user:
                    self.login(user)
                self.assertEqual(self.client.get(edit_url(dinner)).status_code, 403)
                self.assertEqual(self.client.post(edit_url(dinner), form_data(title="Hijacked")).status_code, 403)
                dinner.refresh_from_db()
                self.assertNotEqual(dinner.title, "Hijacked")

    def test_removed_organizer_loses_access_to_their_dinner(self):
        self.organizer.is_organizer = False
        self.organizer.save()
        self.login(self.organizer)
        self.assertEqual(self.client.get(edit_url(self.mine)).status_code, 403)
        self.assertEqual(self.client.get(signups_url(self.mine)).status_code, 403)
        self.assertEqual(self.client.get(plan_url(self.mine)).status_code, 403)

    def test_missing_dinner_is_404_for_staff_and_403_for_others(self):
        self.login(self.staff)
        self.assertEqual(self.client.get("/dinners/99999/edit/").status_code, 404)
        self.client.logout()
        self.login(self.organizer)
        self.assertEqual(self.client.get("/dinners/99999/edit/").status_code, 403)


class CapChangeFromTheEditPageTests(OrganizerTestCase):
    def setUp(self):
        super().setUp()
        self.mine.team_cap = 1
        self.mine.save()
        self.first = Team.objects.create(dinner=self.mine, creator=make_user("a@example.com"), address="x")
        self.waiting = Team.objects.create(
            dinner=self.mine, creator=make_user("b@example.com"), address="x", status=Team.Status.WAITLISTED
        )

    def test_raising_the_cap_moves_the_waitlist_up(self):
        self.login(self.organizer)
        response = self.client.post(edit_url(self.mine), form_data(team_cap="2"), follow=True)
        self.waiting.refresh_from_db()
        self.assertEqual(self.waiting.status, Team.Status.REGISTERED)
        self.assertContains(response, "1 waitlisted team moved up")

    def test_clearing_the_cap_moves_everyone_up(self):
        self.login(self.organizer)
        self.client.post(edit_url(self.mine), form_data(team_cap=""))
        self.waiting.refresh_from_db()
        self.assertEqual(self.waiting.status, Team.Status.REGISTERED)

    def test_lowering_the_cap_demotes_nobody(self):
        self.mine.team_cap = 5
        self.mine.save()
        self.waiting.status = Team.Status.REGISTERED
        self.waiting.save()
        self.login(self.organizer)
        self.client.post(edit_url(self.mine), form_data(team_cap="1"))
        self.assertEqual(Team.objects.filter(dinner=self.mine, status=Team.Status.REGISTERED).count(), 2)

    def test_an_edit_that_leaves_the_cap_alone_moves_nobody(self):
        self.login(self.organizer)
        self.client.post(edit_url(self.mine), form_data(team_cap="1", title="Same cap"))
        self.waiting.refresh_from_db()
        self.assertEqual(self.waiting.status, Team.Status.WAITLISTED)


class SignupsPageTests(OrganizerTestCase):
    def setUp(self):
        super().setUp()
        self.mine.team_cap = 1
        self.mine.save()
        creator = make_user("anna@example.com", first_name="Anna")
        partner = make_user("ben@example.com", first_name="Ben")
        self.team = Team.objects.create(
            dinner=self.mine, creator=creator, partner=partner, address="77 Secret Lane, New Haven",
            dietary_restrictions=["vegan"], dietary_notes="no coriander", latitude=41.31, longitude=-72.92,
        )
        self.waiting = Team.objects.create(
            dinner=self.mine, creator=make_user("cleo@example.com", first_name="Cleo"), address="88 Hidden Road",
            status=Team.Status.WAITLISTED, dietary_restrictions=["gluten_free"],
        )
        Team.objects.create(
            dinner=self.mine, creator=make_user("dan@example.com", first_name="Dan"), address="99 Gone Street",
            status=Team.Status.CANCELLED,
        )

    def test_organizer_sees_teams_status_waitlist_and_diets(self):
        self.login(self.organizer)
        response = self.client.get(signups_url(self.mine))
        self.assertEqual(response.status_code, 200)
        for text in ("Anna &amp; Ben", "Vegan", "no coriander", "Cleo", "Gluten-free", "Dan", "cap 1", "1</strong> on the waitlist", "Waitlist place 1"):
            self.assertContains(response, text)
        self.assertEqual(response.context["waitlisted"][0]["position"], 1)

    def test_no_addresses_emails_or_coordinates_are_shown(self):
        self.login(self.organizer)
        content = self.client.get(signups_url(self.mine)).content.decode()
        for secret in ("77 Secret Lane", "88 Hidden Road", "99 Gone Street", "41.31", "-72.92",
                       "anna@example.com", self.team.invite_token):
            self.assertNotIn(secret, content)

    def test_staff_see_the_page_too(self):
        self.login(self.staff)
        self.assertContains(self.client.get(signups_url(self.mine)), "Anna")

    def test_no_cap_page_says_nobody_is_waitlisted(self):
        self.login(self.organizer)
        self.assertContains(self.client.get(signups_url(self.mine)), "Waitlist")
        self.waiting.delete()
        self.mine.team_cap = None
        self.mine.save()
        self.assertContains(self.client.get(signups_url(self.mine)), "no team cap, so nobody is waitlisted")

    def test_refused_for_other_organizers_participants_and_anonymous(self):
        for user in (self.other, self.participant, None):
            self.client.logout()
            if user:
                self.login(user)
            self.assertEqual(self.client.get(signups_url(self.mine)).status_code, 403)
        self.client.logout()
        self.login(self.organizer)
        self.assertEqual(self.client.get(signups_url(self.legacy)).status_code, 403)

    def test_being_an_organizer_does_not_widen_address_access(self):
        self.assertFalse(can_see_address(self.organizer, self.team))
        self.login(self.organizer)
        self.assertEqual(self.client.get(reverse("teams:detail", args=[self.team.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("teams:detail", args=[self.waiting.pk])).status_code, 404)


class PlanAsOrganizerTests(NoAITestCase, OrganizerTestCase):
    def test_organizer_makes_and_publishes_the_plan_of_their_dinner(self):
        make_teams(self.mine, 9)
        self.login(self.organizer)
        self.assertEqual(self.client.get(plan_url(self.mine)).status_code, 200)
        self.client.post(plan_url(self.mine), {"action": "make"})
        self.assertEqual(MatchPlan.objects.get(dinner=self.mine).status, MatchPlan.Status.DRAFT)
        self.client.post(plan_url(self.mine), {"action": "publish"})
        self.assertEqual(MatchPlan.objects.get(dinner=self.mine).status, MatchPlan.Status.PUBLISHED)

    def test_staff_keep_access_to_every_dinner(self):
        make_teams(self.theirs, 9)
        make_teams(self.legacy, 9)
        self.login(self.staff)
        for dinner in (self.theirs, self.legacy):
            self.assertEqual(self.client.get(plan_url(dinner)).status_code, 200)
            self.client.post(plan_url(dinner), {"action": "make"})
            self.client.post(plan_url(dinner), {"action": "publish"})
            self.assertTrue(MatchPlan.objects.filter(dinner=dinner, status=MatchPlan.Status.PUBLISHED).exists())

    def test_organizer_is_refused_on_another_dinner_for_page_make_and_publish(self):
        make_teams(self.theirs, 9)
        make_teams(self.legacy, 9)
        self.login(self.organizer)
        for dinner in (self.theirs, self.legacy):
            self.assertEqual(self.client.get(plan_url(dinner)).status_code, 403)
            self.assertEqual(self.client.post(plan_url(dinner), {"action": "make"}).status_code, 403)
            self.assertEqual(self.client.post(plan_url(dinner), {"action": "publish"}).status_code, 403)
        self.assertFalse(MatchPlan.objects.exists())

    def test_organizer_cannot_publish_a_draft_they_do_not_own(self):
        make_teams(self.theirs, 9)
        self.login(self.other)
        self.client.post(plan_url(self.theirs), {"action": "make"})
        self.client.logout()
        self.login(self.organizer)
        self.client.post(plan_url(self.theirs), {"action": "publish"})
        self.assertEqual(MatchPlan.objects.get(dinner=self.theirs).status, MatchPlan.Status.DRAFT)

    def test_participant_and_anonymous_are_refused(self):
        make_teams(self.mine, 9)
        for user in (self.participant, None):
            self.client.logout()
            if user:
                self.login(user)
            self.assertEqual(self.client.get(plan_url(self.mine)).status_code, 403)
            self.assertEqual(self.client.post(plan_url(self.mine), {"action": "make"}).status_code, 403)
        self.assertFalse(MatchPlan.objects.exists())

    def test_plan_page_explains_a_count_that_is_not_a_multiple_of_three_without_a_cap(self):
        self.mine.team_cap = None
        self.mine.save()
        make_teams(self.mine, 10)
        self.login(self.organizer)
        response = self.client.get(plan_url(self.mine))
        self.assertContains(response, "multiple of 3")
        self.assertContains(response, 'id="count-explainer"')
        self.assertContains(response, "no team cap, so nobody is waitlisted")

    def test_plan_page_explains_the_count_with_a_cap_too(self):
        make_teams(self.mine, 10)
        self.login(self.organizer)
        self.assertContains(self.client.get(plan_url(self.mine)), "The cap is 10")

    def test_no_cap_matches_every_complete_registered_team(self):
        self.mine.team_cap = None
        self.mine.save()
        make_teams(self.mine, 12)
        self.login(self.organizer)
        self.client.post(plan_url(self.mine), {"action": "make"})
        self.assertEqual(MatchPlan.objects.get(dinner=self.mine).stops.count(), 12)


class LinksTests(OrganizerTestCase):
    def test_dinner_page_links_for_the_dinners_organizer_and_staff(self):
        for user in (self.organizer, self.staff):
            self.client.logout()
            self.login(user)
            response = self.client.get(reverse("dinners:detail", args=[self.mine.pk]))
            for target in (edit_url(self.mine), signups_url(self.mine), plan_url(self.mine)):
                self.assertContains(response, f'href="{target}"')

    def test_dinner_page_has_no_manage_links_for_anyone_else(self):
        for user in (self.other, self.participant, None):
            self.client.logout()
            if user:
                self.login(user)
            response = self.client.get(reverse("dinners:detail", args=[self.mine.pk]))
            self.assertNotContains(response, edit_url(self.mine))
            self.assertNotContains(response, plan_url(self.mine))

    def test_nav_links(self):
        self.login(self.organizer)
        response = self.client.get("/")
        self.assertContains(response, 'href="/organize/"')
        self.assertNotContains(response, 'href="/admin/"')
        self.client.logout()
        self.login(self.staff)
        response = self.client.get("/")
        self.assertContains(response, 'href="/organize/"')
        self.assertContains(response, 'href="/admin/"')
        self.client.logout()
        self.login(self.participant)
        self.assertNotContains(self.client.get("/"), 'href="/organize/"')
        self.client.logout()
        self.assertNotContains(self.client.get("/"), 'href="/organize/"')

    def test_organize_page_lists_only_the_organizers_own_dinners(self):
        self.login(self.organizer)
        response = self.client.get("/organize/")
        self.assertContains(response, "Mine")
        self.assertNotContains(response, "Theirs")
        self.assertNotContains(response, "Made by the team")
        self.assertContains(response, 'href="/dinners/new/"')

    def test_organize_page_lists_every_dinner_for_staff(self):
        self.login(self.staff)
        response = self.client.get("/organize/")
        for title in ("Mine", "Theirs", "Made by the team"):
            self.assertContains(response, title)
        self.assertContains(response, 'href="/organizers/"')

    def test_the_403_page_uses_the_app_design(self):
        self.login(self.participant)
        response = self.client.get(NEW)
        self.assertContains(response, "Not allowed", status_code=403)
