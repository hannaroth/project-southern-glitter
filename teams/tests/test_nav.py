from datetime import timedelta

from django.test import TestCase

from teams.models import Team

from .helpers import make_dinner, make_user


class HeaderNavigationTests(TestCase):
    """#52 part 1: the shared header shows the brand, the admin link for staff and a "My team" link."""

    def test_brand_and_dinners_link_on_every_page(self):
        response = self.client.get("/")
        self.assertContains(response, "Running Dinner")
        self.assertContains(response, 'class="brand"')
        self.assertContains(response, "Dinners</a>")

    def test_admin_link_only_for_staff(self):
        member = make_user("member@example.com")
        self.client.force_login(member)
        self.assertNotContains(self.client.get("/"), 'href="/admin/"')

        admin = make_user("admin@example.com", is_staff=True)
        self.client.force_login(admin)
        self.assertContains(self.client.get("/"), 'href="/admin/"')

    def test_admin_link_hidden_when_logged_out(self):
        self.assertNotContains(self.client.get("/"), 'href="/admin/"')

    def test_my_team_link_for_upcoming_team_creator_and_partner(self):
        creator = make_user("creator@example.com")
        partner = make_user("partner@example.com")
        team = Team.objects.create(dinner=make_dinner(), creator=creator, partner=partner)
        for user in (creator, partner):
            self.client.force_login(user)
            self.assertContains(self.client.get("/"), f'href="/teams/{team.pk}/"')

    def test_no_my_team_link_without_a_team(self):
        self.client.force_login(make_user("solo@example.com"))
        self.assertNotContains(self.client.get("/"), "My team")

    def test_no_my_team_link_for_cancelled_or_past_team(self):
        user = make_user("gone@example.com")
        Team.objects.create(dinner=make_dinner(), creator=user, status=Team.Status.CANCELLED)
        Team.objects.create(dinner=make_dinner(title="Old", deadline_in=-timedelta(days=10)), creator=user)
        self.client.force_login(user)
        self.assertNotContains(self.client.get("/"), "My team")


class AbTestPageUnchangedTests(TestCase):
    def test_ab_page_does_not_use_the_new_header(self):
        response = self.client.get("/c6a680e")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'class="site-header"')


class BrandLogoTests(TestCase):
    def test_header_shows_handsome_dan_artwork(self):
        response = self.client.get("/")
        self.assertContains(response, 'src="/static/rd/handsome-dan.png" alt="Handsome Dan"')
        self.assertNotContains(response, "🐶")

    def test_header_has_no_emoji(self):
        admin = make_user("admin@example.com", is_staff=True)
        Team.objects.create(dinner=make_dinner(), creator=admin)
        self.client.force_login(admin)
        html = self.client.get("/").content.decode()
        header = html[html.index('<header class="site-header">'):html.index("</header>")]
        self.assertFalse([c for c in header if ord(c) >= 0x2190 and c != "·"], header)


class PhoneMenuTests(TestCase):
    """#52 header 2.0: on phones the logged-in links fold into one <details> menu."""

    def menu(self, html):
        start = html.index('<ul class="nav-menu">')
        return html[start:html.index("</details>", start)]

    def test_logged_out_has_no_menu(self):
        html = self.client.get("/").content.decode()
        self.assertNotIn('class="nav-menu"', html)
        self.assertIn('href="/login/"', html)
        self.assertIn('class="nav-cta"', html)

    def test_menu_holds_greeting_links_and_logout(self):
        admin = make_user("admin@example.com", is_staff=True, first_name="Ada")
        team = Team.objects.create(dinner=make_dinner(), creator=admin)
        self.client.force_login(admin)
        menu = self.menu(self.client.get("/").content.decode())
        self.assertIn('<details class="dropdown">', menu)
        self.assertIn("Hi, Ada", menu)
        self.assertIn('href="/"', menu)
        self.assertIn(f'href="/teams/{team.pk}/"', menu)
        self.assertIn('href="/admin/"', menu)
        self.assertIn('action="/logout/"', menu)
        self.assertIn("csrfmiddlewaretoken", menu)

    def test_menu_hides_admin_and_team_when_not_applicable(self):
        self.client.force_login(make_user("solo@example.com"))
        menu = self.menu(self.client.get("/").content.decode())
        self.assertNotIn('href="/admin/"', menu)
        self.assertNotIn("My team", menu)
        self.assertIn('action="/logout/"', menu)
