"""Create the demo data and grader accounts. Safe to run any number of times.

Passwords come from SEED_ADMIN_PASSWORD and SEED_MEMBER_PASSWORD, never from the repo.
On a re-run, accounts (found by email) get the env password and the seeded role flags
again; dinners (found by title) keep a date that is still today or later and are moved
to a new upcoming date once theirs has passed. Nothing is duplicated.

It also seeds "Matching Demo" (#17): a dinner with closed sign-ups, 9 complete registered
teams of fake @example.com users (one of them is member@example.com's team) and a
published fallback plan. The fake users have no usable password.
"""

import os
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from dinners.models import Dinner
from matching.models import MatchPlan, save_plan
from matching.rules import check_plan, fallback_plan
from matching.services import matched_teams, publish_plan, published_plan
from teams.models import Team

DEMO_PLAN_NOTE = "Demo plan made with the fixed rotation when the demo data was seeded."

ACCOUNTS = [
    {
        "email": "admin@example.com",
        "env": "SEED_ADMIN_PASSWORD",
        "first_name": "Ada",
        "last_name": "Admin",
        "is_staff": True,
        "is_superuser": True,
    },
    {
        "email": "member@example.com",
        "env": "SEED_MEMBER_PASSWORD",
        "first_name": "Max",
        "last_name": "Member",
        "is_staff": False,
        "is_superuser": False,
    },
]

# (title, theme, after-party name, after-party address, team cap, days after the first dinner date)
DINNERS = [
    ("Around the World", "Each course from a different country", "To be announced downtown", "100 Demo Street, New Haven, CT 06510", 12, 0),
    ("Through the Eras", "Each course from a different decade", "Student lounge (demo)", "200 Example Avenue, New Haven, CT 06511", 12, 14),
    ("No Theme, Just Dinner", "Cook whatever you love", "Place to be announced", "300 Sample Road, New Haven, CT 06520", 9, 28),
]

# A dinner whose sign-ups are closed, with 9 complete teams and a published plan (#17),
# so graders can open the plan page and the member's evening straight away.
DEMO_TITLE = "Matching Demo"
DEMO_THEME = "A finished sign-up with a published plan"
DEMO_AFTER_PARTY = ("Demo after-party", "400 Placeholder Lane, New Haven, CT 06510", 41.3083, -72.9279)
# (creator email, creator first name, partner email, partner first name, address, course, diets, latitude, longitude)
# Fixed New Haven coordinates, so a deploy never calls a geocoder.
DEMO_TEAMS = [
    ("member@example.com", None, "demo.partner01@example.com", "Mia", "11 Demo Street, New Haven, CT 06511", "starter", ["vegetarian"], 41.3105, -72.926),
    ("demo.host02@example.com", "Ben", "demo.partner02@example.com", "Cleo", "22 Demo Street, New Haven, CT 06511", "main", [], 41.3163, -72.9223),
    ("demo.host03@example.com", "Dev", "demo.partner03@example.com", "Ella", "33 Demo Street, New Haven, CT 06511", "dessert", ["gluten_free"], 41.3071, -72.9301),
    ("demo.host04@example.com", "Finn", "demo.partner04@example.com", "Gia", "44 Example Avenue, New Haven, CT 06510", "no_preference", [], 41.3012, -72.9195),
    ("demo.host05@example.com", "Hugo", "demo.partner05@example.com", "Ivy", "55 Example Avenue, New Haven, CT 06510", "starter", ["vegan"], 41.322, -72.933),
    ("demo.host06@example.com", "Jay", "demo.partner06@example.com", "Kim", "66 Example Avenue, New Haven, CT 06510", "main", ["nut_allergy"], 41.3278, -72.917),
    ("demo.host07@example.com", "Leo", "demo.partner07@example.com", "Mara", "77 Sample Road, New Haven, CT 06520", "dessert", [], 41.2985, -72.935),
    ("demo.host08@example.com", "Nico", "demo.partner08@example.com", "Ola", "88 Sample Road, New Haven, CT 06520", "no_preference", ["dairy_free"], 41.315, -72.94),
    ("demo.host09@example.com", "Pia", "demo.partner09@example.com", "Quinn", "99 Sample Road, New Haven, CT 06520", "no_preference", [], 41.304, -72.912),
]

STARTER_TIME = time(18, 0)
MAIN_TIME = time(19, 30)
DESSERT_TIME = time(21, 0)


def signup_deadline_for(dinner_date):
    """Two days before the dinner at 23:59 project time (America/New_York)."""
    day = dinner_date - timedelta(days=2)
    return timezone.make_aware(datetime.combine(day, time(23, 59)))


def first_dinner_date(today):
    """The next Saturday that is at least 7 days away."""
    earliest = today + timedelta(days=7)
    return earliest + timedelta(days=(5 - earliest.weekday()) % 7)


class Command(BaseCommand):
    help = "Create the grader accounts and demo dinners, including a matched one (safe to run twice)."

    def handle(self, *args, **options):
        passwords = {a["env"]: os.environ.get(a["env"], "") for a in ACCOUNTS}
        missing = [name for name, value in passwords.items() if not value]
        if missing:
            raise CommandError(
                "Missing environment variable(s): " + ", ".join(missing) + ". Nothing was created."
            )

        with transaction.atomic():
            for account in ACCOUNTS:
                self.seed_user(account, passwords[account["env"]])
            base = first_dinner_date(timezone.localdate())
            for title, theme, name, address, cap, offset in DINNERS:
                self.seed_dinner(title, theme, name, address, cap, base + timedelta(days=offset))
            self.seed_matching_demo(base)

    def seed_user(self, account, password):
        User = get_user_model()
        fields = {k: account[k] for k in ("first_name", "last_name", "is_staff", "is_superuser")}
        user = User.objects.filter(email=account["email"]).first()
        if user is None:
            User.objects.create_user(account["email"], password, **fields)
            self.stdout.write(f"{account['email']}: created")
            return
        changed = False
        for name, value in fields.items():
            if getattr(user, name) != value:
                setattr(user, name, value)
                changed = True
        if not user.check_password(password):
            user.set_password(password)
            changed = True
        if changed:
            user.save()
        self.stdout.write(f"{account['email']}: {'updated' if changed else 'unchanged'}")

    def seed_dinner(self, title, theme, name, address, cap, new_date):
        dinner = Dinner.objects.filter(title=title).order_by("pk").first()
        if dinner is None:
            Dinner.objects.create(
                title=title,
                theme=theme,
                date=new_date,
                starter_time=STARTER_TIME,
                main_time=MAIN_TIME,
                dessert_time=DESSERT_TIME,
                after_party_name=name,
                after_party_address=address,
                team_cap=cap,
                signup_deadline=signup_deadline_for(new_date),
            )
            self.stdout.write(f"{title}: created")
            return
        values = {
            "theme": theme,
            "starter_time": STARTER_TIME,
            "main_time": MAIN_TIME,
            "dessert_time": DESSERT_TIME,
            "after_party_name": name,
            "after_party_address": address,
            "team_cap": cap,
        }
        if dinner.date < timezone.localdate():
            values["date"] = new_date
        values["signup_deadline"] = signup_deadline_for(values.get("date", dinner.date))
        changed = False
        for field, value in values.items():
            if getattr(dinner, field) != value:
                setattr(dinner, field, value)
                changed = True
        if changed:
            dinner.save()
        self.stdout.write(f"{title}: {'updated' if changed else 'unchanged'}")

    def seed_matching_demo(self, new_date):
        """The "Matching Demo" dinner: closed sign-ups, 9 complete teams, a published plan."""
        dinner = Dinner.objects.filter(title=DEMO_TITLE).order_by("pk").first()
        # Sign-ups closed yesterday at 23:59, so the demo looks like a finished sign-up.
        closed = timezone.make_aware(datetime.combine(timezone.localdate() - timedelta(days=1), time(23, 59)))
        values = {
            "theme": DEMO_THEME,
            "starter_time": STARTER_TIME,
            "main_time": MAIN_TIME,
            "dessert_time": DESSERT_TIME,
            "after_party_name": DEMO_AFTER_PARTY[0],
            "after_party_address": DEMO_AFTER_PARTY[1],
            "after_party_latitude": DEMO_AFTER_PARTY[2],
            "after_party_longitude": DEMO_AFTER_PARTY[3],
            "team_cap": len(DEMO_TEAMS),
        }
        if dinner is None:
            dinner = Dinner.objects.create(title=DEMO_TITLE, date=new_date, signup_deadline=closed, **values)
            changed = True
        else:
            if dinner.date < timezone.localdate():
                values["date"] = new_date
            if dinner.signup_deadline > timezone.now():
                values["signup_deadline"] = closed
            changed = False
            for field, value in values.items():
                if getattr(dinner, field) != value:
                    setattr(dinner, field, value)
                    changed = True
            if changed:
                dinner.save()

        for creator_email, creator_name, partner_email, partner_name, address, course, diets, lat, lng in DEMO_TEAMS:
            creator = self.demo_user(creator_email, creator_name)
            partner = self.demo_user(partner_email, partner_name)
            changed |= self.demo_team(dinner, creator, partner, address, course, diets, lat, lng)
        changed |= self.demo_plan(dinner)
        self.stdout.write(f"{DEMO_TITLE}: {'updated' if changed else 'unchanged'}")

    def demo_user(self, email, first_name):
        """A fake demo participant who can't log in (no usable password); grader accounts are left as they are."""
        User = get_user_model()
        user = User.objects.filter(email=email).first()
        if user is None:
            user = User.objects.create_user(email, None, first_name=first_name, last_name="Demo")
        return user

    def demo_team(self, dinner, creator, partner, address, course, diets, lat, lng):
        """Make sure `creator` has a complete, registered team for the demo dinner."""
        team = Team.objects.filter(dinner=dinner, creator=creator).order_by("pk").first()
        values = {
            "partner": partner,
            "address": address,
            "preferred_course": course,
            "dietary_restrictions": diets,
            "latitude": lat,
            "longitude": lng,
            "status": Team.Status.REGISTERED,
            "cancelled_at": None,
        }
        if team is None:
            Team.objects.create(dinner=dinner, creator=creator, **values)
            return True
        changed = False
        for field, value in values.items():
            if getattr(team, field) != value:
                setattr(team, field, value)
                changed = True
        if changed:
            team.save()
        return changed

    def demo_plan(self, dinner):
        """Keep one valid published fallback plan; make a new one if it is missing or out of date."""
        team_ids = list(matched_teams(dinner).values_list("pk", flat=True))
        plan = published_plan(dinner)
        if plan is not None and not check_plan(team_ids, plan.as_plan()):
            return False
        MatchPlan.objects.filter(dinner=dinner).delete()
        # The fixed rotation, never the AI, so a deploy never calls OpenRouter.
        preferences = dict(matched_teams(dinner).values_list("pk", "preferred_course"))
        save_plan(dinner, fallback_plan(team_ids, preferences), MatchPlan.Source.FALLBACK, DEMO_PLAN_NOTE)
        publish_plan(dinner)
        return True
