"""Look and feel part 2 (#52): dinner cards with course times and spots left, one shared stylesheet."""

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from dinners.tests.test_home import make
from dinners.views import spots_left
from teams.models import Team

User = get_user_model()


def add_team(dinner, email, status=Team.Status.REGISTERED):
    user = User.objects.create_user(email, "pw-12345-xyz")
    return Team.objects.create(dinner=dinner, creator=user, address="1 Elm St", status=status)


class SpotsLeftTests(SimpleTestCase):
    def test_counts_down_and_never_below_zero(self):
        self.assertEqual(spots_left(10, 0), 10)
        self.assertEqual(spots_left(10, 9), 1)
        self.assertEqual(spots_left(10, 10), 0)
        self.assertEqual(spots_left(10, 12), 0)


class HomeCardTests(TestCase):
    def test_card_shows_course_times_and_spots_left(self):
        dinner = make("Card Feast", 3, team_cap=3)
        add_team(dinner, "a@example.com")
        add_team(dinner, "b@example.com", status=Team.Status.WAITLISTED)
        add_team(dinner, "c@example.com", status=Team.Status.CANCELLED)
        response = self.client.get("/")
        self.assertContains(response, 'class="dinner-card"')
        for text in ["6:00 PM", "7:30 PM", "9:00 PM"]:
            self.assertContains(response, text)
        # Only registered teams hold a spot.
        self.assertContains(response, "2 spots left")

    def test_one_spot_is_singular(self):
        dinner = make("Almost Full", 3, team_cap=2)
        add_team(dinner, "a@example.com")
        self.assertContains(self.client.get("/"), "1 spot left")

    def test_full_dinner_says_full(self):
        dinner = make("Full Feast", 3, team_cap=1)
        add_team(dinner, "a@example.com")
        response = self.client.get("/")
        self.assertContains(response, "Full</span>")
        self.assertNotContains(response, "spots left")

    def test_each_dinner_counts_its_own_teams(self):
        busy = make("Busy Feast", 3, team_cap=5)
        make("Quiet Feast", 4, team_cap=5)
        add_team(busy, "a@example.com")
        add_team(busy, "b@example.com")
        dinners = {d.title: d.spots_left for d in self.client.get("/").context["dinners"]}
        self.assertEqual(dinners, {"Busy Feast": 3, "Quiet Feast": 5})

    def test_card_links_to_dinner_page(self):
        dinner = make("Link Feast", 3)
        self.assertContains(self.client.get("/"), f'href="/dinners/{dinner.pk}/" role="button"')


class DetailCardTests(TestCase):
    def test_detail_shows_spots_left_out_of_cap(self):
        dinner = make("Detail Feast", 5, team_cap=4)
        add_team(dinner, "a@example.com")
        self.assertContains(self.client.get(f"/dinners/{dinner.pk}/"), "3 of 4 spots left")

    def test_detail_full(self):
        dinner = make("Full Detail", 5, team_cap=1)
        add_team(dinner, "a@example.com")
        response = self.client.get(f"/dinners/{dinner.pk}/")
        self.assertContains(response, 'id="spots">Full</span>')


class StylesheetTests(TestCase):
    def test_every_page_uses_the_shared_stylesheet_after_pico(self):
        dinner = make("Style Feast", 5)
        for url in ["/", f"/dinners/{dinner.pk}/", "/login/", "/signup/"]:
            html = self.client.get(url).content.decode()
            self.assertIn('href="/static/rd/rd.css"', html, url)
            self.assertLess(html.index("pico"), html.index("rd.css"), url)

    def test_ab_test_page_is_untouched(self):
        self.assertNotContains(self.client.get("/c6a680e"), "rd.css")
