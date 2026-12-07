"""The organizer role and the shared "who may manage this dinner" check (#81)."""

from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.test import TestCase

from dinners.permissions import can_create_dinner, can_manage_dinner
from teams.tests.helpers import make_dinner, make_user


class CanManageDinnerTests(TestCase):
    def setUp(self):
        self.organizer = make_user("org@example.com", is_organizer=True)
        self.other_organizer = make_user("other-org@example.com", is_organizer=True)
        self.staff = make_user("staff@example.com", is_staff=True)
        self.participant = make_user("guest@example.com")
        self.dinner = make_dinner("Mine")
        self.dinner.organizer = self.organizer
        self.dinner.save()
        self.legacy = make_dinner("Made by the team")  # no organizer

    def test_staff_manage_every_dinner(self):
        self.assertTrue(can_manage_dinner(self.staff, self.dinner))
        self.assertTrue(can_manage_dinner(self.staff, self.legacy))

    def test_organizer_manages_only_their_own_dinner(self):
        self.assertTrue(can_manage_dinner(self.organizer, self.dinner))
        self.assertFalse(can_manage_dinner(self.organizer, self.legacy))
        self.assertFalse(can_manage_dinner(self.other_organizer, self.dinner))

    def test_participant_and_anonymous_manage_nothing(self):
        self.assertFalse(can_manage_dinner(self.participant, self.dinner))
        self.assertFalse(can_manage_dinner(AnonymousUser(), self.dinner))

    def test_losing_the_role_loses_access_to_dinners_already_created(self):
        self.organizer.is_organizer = False
        self.organizer.save()
        self.dinner.refresh_from_db()
        self.assertEqual(self.dinner.organizer, self.organizer)
        self.assertFalse(can_manage_dinner(self.organizer, self.dinner))

    def test_inactive_user_manages_nothing(self):
        self.organizer.is_active = False
        self.assertFalse(can_manage_dinner(self.organizer, self.dinner))

    def test_deleted_organizer_leaves_the_dinner_without_one(self):
        self.organizer.delete()
        self.dinner.refresh_from_db()
        self.assertIsNone(self.dinner.organizer_id)
        self.assertFalse(can_manage_dinner(self.other_organizer, self.dinner))


class CanCreateDinnerTests(TestCase):
    def test_who_may_create(self):
        self.assertTrue(can_create_dinner(make_user("o@example.com", is_organizer=True)))
        self.assertTrue(can_create_dinner(make_user("s@example.com", is_staff=True)))
        self.assertFalse(can_create_dinner(make_user("p@example.com")))
        self.assertFalse(can_create_dinner(AnonymousUser()))


class RoleColumnsAreSafeForOldCodeTests(TestCase):
    """Deploys migrate while the old code still serves (docs/sprint-4-plan.md), so new columns need defaults or NULL."""

    def columns(self, table):
        with connection.cursor() as cursor:
            description = connection.introspection.get_table_description(cursor, table)
        return {column.name: column for column in description}

    def test_is_organizer_has_a_database_default(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "select column_default from information_schema.columns "
                "where table_name = 'accounts_user' and column_name = 'is_organizer'"
            )
            default = cursor.fetchone()[0]
        self.assertIn("false", default.lower())

    def test_dinner_organizer_is_nullable(self):
        self.assertTrue(self.columns("dinners_dinner")["organizer_id"].null_ok)

    def test_old_code_style_insert_without_the_new_columns_works(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "insert into accounts_user (password, is_superuser, email, first_name, last_name, "
                "is_staff, is_active, date_joined) "
                "values ('x', false, 'old@example.com', '', '', false, true, now())"
            )
        from accounts.models import User

        self.assertFalse(User.objects.get(email="old@example.com").is_organizer)
