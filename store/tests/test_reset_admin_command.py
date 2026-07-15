from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

User = get_user_model()


class ResetAdminCommandTests(TestCase):
    def test_creates_superuser_when_none_exists(self):
        out = StringIO()
        call_command("reset_admin", "--password", "Sup3r-Secure-Pass!", stdout=out)

        self.assertEqual(User.objects.filter(is_superuser=True).count(), 1)
        user = User.objects.get(username="admin")
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password("Sup3r-Secure-Pass!"))
        self.assertIn("Username: admin", out.getvalue())

    def test_resets_existing_superuser_password_and_renames_it(self):
        existing = User.objects.create_superuser(
            username="Rutuja", email="owner@example.com", password="old-password-123",
        )

        call_command("reset_admin", "--password", "New-Secure-Pass!2", stdout=StringIO())

        existing.refresh_from_db()
        self.assertEqual(existing.username, "admin")
        self.assertTrue(existing.is_staff)
        self.assertTrue(existing.is_superuser)
        self.assertTrue(existing.check_password("New-Secure-Pass!2"))
        self.assertFalse(existing.check_password("old-password-123"))
        # Renamed in place — not deleted and recreated.
        self.assertEqual(User.objects.filter(is_superuser=True).count(), 1)
        self.assertEqual(existing.email, "owner@example.com")  # untouched when --email not passed

    def test_idempotent_running_twice_does_not_duplicate(self):
        call_command("reset_admin", "--password", "First-Pass-123!", stdout=StringIO())
        call_command("reset_admin", "--password", "Second-Pass-456!", stdout=StringIO())

        self.assertEqual(User.objects.filter(is_superuser=True).count(), 1)
        user = User.objects.get(username="admin")
        self.assertTrue(user.check_password("Second-Pass-456!"))

    def test_dry_run_makes_no_changes(self):
        User.objects.create_superuser(username="Rutuja", email="owner@example.com", password="old-password-123")

        call_command("reset_admin", "--dry-run", stdout=StringIO())

        user = User.objects.get(username="Rutuja")
        self.assertTrue(user.check_password("old-password-123"))
        self.assertEqual(User.objects.count(), 1)

    def test_does_not_touch_other_users_or_data(self):
        from decimal import Decimal
        from store.models import Category, Product

        User.objects.create_user(username="shopper", email="shopper@example.com", password="whatever-123")
        category = Category.objects.create(name="Men", slug="men")
        Product.objects.create(name="Existing Tee", price=Decimal("499.00"), category=category, stock=5)

        call_command("reset_admin", "--password", "Some-Secure-Pass!1", stdout=StringIO())

        self.assertTrue(User.objects.filter(username="shopper").exists())
        self.assertTrue(Product.objects.filter(name="Existing Tee").exists())
        self.assertTrue(Category.objects.filter(slug="men").exists())

    def test_refuses_rename_that_collides_with_a_different_account(self):
        User.objects.create_user(username="admin", email="someone-else@example.com", password="whatever-123")
        User.objects.create_superuser(username="Rutuja", email="owner@example.com", password="old-password-123")

        with self.assertRaises(CommandError):
            call_command("reset_admin", "--password", "New-Secure-Pass!2", stdout=StringIO())

        # Nothing was touched by the failed rename attempt.
        self.assertTrue(User.objects.filter(username="Rutuja", is_superuser=True).exists())
        self.assertTrue(User.objects.filter(username="admin", is_superuser=False).exists())

    def test_generates_and_prints_password_when_not_provided(self):
        out = StringIO()
        call_command("reset_admin", stdout=out)

        output = out.getvalue()
        self.assertIn("New password (shown once, not logged anywhere):", output)
        user = User.objects.get(username="admin")
        self.assertTrue(user.has_usable_password())
