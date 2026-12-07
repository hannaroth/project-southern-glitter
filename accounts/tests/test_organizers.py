"""The staff page that makes users organizers and undoes it (#81)."""

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from teams.tests.helpers import make_user

URL = "/organizers/"


class OrganizersPageTests(TestCase):
    def setUp(self):
        self.staff = make_user("staff@example.com", is_staff=True)
        self.person = make_user("friend@example.com", first_name="Fran")

    def test_url_name(self):
        self.assertEqual(reverse("organizers"), URL)

    def test_staff_can_open_it_and_see_current_organizers(self):
        make_user("org@example.com", is_organizer=True)
        self.client.force_login(self.staff)
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "org@example.com")

    def test_staff_makes_a_user_an_organizer_who_stays_non_staff(self):
        self.client.force_login(self.staff)
        response = self.client.post(URL, {"action": "add", "email": " Friend@Example.com "})
        self.assertRedirects(response, URL)
        self.person.refresh_from_db()
        self.assertTrue(self.person.is_organizer)
        self.assertFalse(self.person.is_staff)
        self.assertFalse(self.person.is_superuser)

    def test_staff_removes_the_role_again(self):
        self.person.is_organizer = True
        self.person.save()
        self.client.force_login(self.staff)
        self.client.post(URL, {"action": "remove", "user": self.person.pk})
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_organizer)

    def test_unknown_email_is_refused_with_a_message(self):
        self.client.force_login(self.staff)
        response = self.client.post(URL, {"action": "add", "email": "nobody@example.com"})
        self.assertContains(response, "There is no account with that email address")
        self.assertFalse(User.objects.filter(email="nobody@example.com").exists())

    def test_staff_cannot_be_made_organizers(self):
        other_staff = make_user("other-staff@example.com", is_staff=True)
        self.client.force_login(self.staff)
        response = self.client.post(URL, {"action": "add", "email": other_staff.email})
        self.assertContains(response, "already runs every dinner")
        other_staff.refresh_from_db()
        self.assertFalse(other_staff.is_organizer)

    def test_removing_someone_who_is_not_an_organizer_changes_nothing(self):
        self.client.force_login(self.staff)
        self.client.post(URL, {"action": "remove", "user": self.person.pk})
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_organizer)

    def test_unknown_action_is_a_bad_request(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(URL, {"action": "dance"}).status_code, 400)

    def test_posting_needs_the_csrf_token(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        self.assertEqual(client.post(URL, {"action": "add", "email": self.person.email}).status_code, 403)


class OrganizersPageRefusalTests(TestCase):
    """Only staff: organizers, participants and anonymous visitors get 403 on GET and POST and change nothing."""

    def setUp(self):
        self.person = make_user("friend@example.com")
        self.organizer = make_user("org@example.com", is_organizer=True)
        self.participant = make_user("guest@example.com")

    def attempts(self):
        yield "anonymous", None
        yield "participant", self.participant
        yield "organizer", self.organizer

    def test_everyone_but_staff_gets_403(self):
        for label, user in self.attempts():
            with self.subTest(label):
                self.client.logout()
                if user:
                    self.client.force_login(user)
                self.assertEqual(self.client.get(URL).status_code, 403)
                add = self.client.post(URL, {"action": "add", "email": self.person.email})
                self.assertEqual(add.status_code, 403)
                remove = self.client.post(URL, {"action": "remove", "user": self.organizer.pk})
                self.assertEqual(remove.status_code, 403)
        self.person.refresh_from_db()
        self.organizer.refresh_from_db()
        self.assertFalse(self.person.is_organizer)
        self.assertTrue(self.organizer.is_organizer)

    def test_an_organizer_cannot_make_themselves_staff_through_the_page(self):
        self.client.force_login(self.organizer)
        self.client.post(URL, {"action": "add", "email": self.organizer.email})
        self.organizer.refresh_from_db()
        self.assertFalse(self.organizer.is_staff)


class OrganizerDjangoAdminTests(TestCase):
    def test_organizers_cannot_use_the_django_admin(self):
        organizer = make_user("org@example.com", is_organizer=True)
        self.client.force_login(organizer)
        for path in ("/admin/", "/admin/dinners/dinner/", "/admin/accounts/user/", "/admin/accounts/user/1/change/"):
            with self.subTest(path):
                response = self.client.get(path)
                # Django sends users who aren't staff to the admin login form; it never shows admin pages.
                self.assertIn(response.status_code, (302, 403))
                if response.status_code == 302:
                    self.assertIn("/admin/login/", response["Location"])
        self.assertNotContains(self.client.get("/"), 'href="/admin/"')


class OrganizersBadInputTests(TestCase):
    def setUp(self):
        self.staff = make_user("staff@example.com", is_staff=True)
        self.client.force_login(self.staff)

    def test_remove_with_a_missing_or_non_numeric_user_is_a_friendly_error(self):
        for value in (None, "", "abc", "1.5", "-1", "9" * 40, "\x00"):
            data = {"action": "remove"} if value is None else {"action": "remove", "user": value}
            response = self.client.post(URL, data, follow=True)
            self.assertEqual(response.status_code, 200, value)
            self.assertContains(response, "That person is not an organizer.")

    def test_add_with_a_nul_character_in_the_email_is_a_friendly_error(self):
        response = self.client.post(URL, {"action": "add", "email": "a\x00b@example.com"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "There is no account with that email address")
