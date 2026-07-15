from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from store.models import Category, Product


class SeedCommandSafetyTests(TestCase):
    def test_refuses_to_run_against_existing_catalog_without_force(self):
        category = Category.objects.create(name="Men", slug="men")
        Product.objects.create(name="Existing Tee", price=Decimal("499.00"), category=category, stock=5)

        with self.assertRaises(CommandError):
            call_command("populate_products", stdout=StringIO())

        # Nothing was touched — the existing product/category survive.
        self.assertTrue(Product.objects.filter(name="Existing Tee").exists())
        self.assertTrue(Category.objects.filter(slug="men").exists())

    def test_dry_run_makes_no_changes(self):
        category = Category.objects.create(name="Men", slug="men")
        Product.objects.create(name="Existing Tee", price=Decimal("499.00"), category=category, stock=5)

        call_command("populate_products", "--dry-run", stdout=StringIO())

        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(Category.objects.count(), 1)

    def test_force_reseeds_the_catalog(self):
        category = Category.objects.create(name="Men", slug="men")
        Product.objects.create(name="Existing Tee", price=Decimal("499.00"), category=category, stock=5)

        call_command("populate_products", "--force", stdout=StringIO())

        self.assertFalse(Product.objects.filter(name="Existing Tee").exists())
        self.assertTrue(Product.objects.exists())  # reseeded with the real sample catalog
        self.assertTrue(Category.objects.filter(slug="men").exists())

    def test_runs_freely_against_an_empty_database(self):
        # No --force needed when there's nothing to protect.
        call_command("populate_products", stdout=StringIO())
        self.assertTrue(Product.objects.exists())
        self.assertTrue(Category.objects.exists())
