"""Look and feel part 2 (#52): dinner cards with course times, one shared stylesheet."""

from django.test import TestCase

from dinners.tests.test_home import make


class HomeCardTests(TestCase):
    def test_card_shows_course_times(self):
        make("Card Feast", 3)
        response = self.client.get("/")
        self.assertContains(response, 'class="dinner-card"')
        for text in ["6:00 PM", "7:30 PM", "9:00 PM"]:
            self.assertContains(response, text)

    def test_card_links_to_dinner_page(self):
        dinner = make("Link Feast", 3)
        self.assertContains(self.client.get("/"), f'href="/dinners/{dinner.pk}/" role="button"')

    def test_no_spots_left_count(self):
        # Nicola decided on Dec 2 not to show how many spots are left.
        dinner = make("Quiet Feast", 3)
        self.assertNotContains(self.client.get("/"), "spots left")
        self.assertNotContains(self.client.get("/"), "spot left")
        self.assertNotContains(self.client.get(f"/dinners/{dinner.pk}/"), "spots left")


class StylesheetTests(TestCase):
    def test_every_page_uses_the_shared_stylesheet_after_pico(self):
        dinner = make("Style Feast", 5)
        for url in ["/", f"/dinners/{dinner.pk}/", "/login/", "/signup/"]:
            html = self.client.get(url).content.decode()
            self.assertIn('href="/static/rd/rd.css"', html, url)
            self.assertLess(html.index("pico"), html.index("rd.css"), url)

    def test_ab_test_page_is_untouched(self):
        self.assertNotContains(self.client.get("/c6a680e"), "rd.css")
