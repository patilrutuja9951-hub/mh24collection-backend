import json
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase

from store.models import Category, OrderItem, Product


def order_payload(product_id, qty=1):
    return {
        "items": [{"product_id": product_id, "qty": qty, "size": "M", "color": "Black"}],
        "shipping": {
            "full_name": "Jane Doe", "email": "jane@example.com", "phone": "9999999999",
            "address": "123 Main St", "city": "Pune", "pincode": "411001",
        },
        "payment_method": "cod",
    }


class OrderCreationInventoryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.category = Category.objects.create(name="Men", slug="men")
        self.product = Product.objects.create(name="Test Tee", price=Decimal("499.00"), category=self.category, stock=5)

    def test_order_creation_decrements_stock(self):
        res = self.client.post(
            "/api/orders/create/",
            data=json.dumps(order_payload(self.product.id, qty=2)),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)

    def test_out_of_stock_purchase_is_rejected(self):
        res = self.client.post(
            "/api/orders/create/",
            data=json.dumps(order_payload(self.product.id, qty=999)),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 409)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)  # untouched — the whole transaction rolled back

    def test_cancelling_twice_only_restores_stock_once(self):
        create_res = self.client.post(
            "/api/orders/create/",
            data=json.dumps(order_payload(self.product.id, qty=2)),
            content_type="application/json",
        )
        data = create_res.json()
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)  # decremented once at creation

        cancel_body = json.dumps({"cancel_token": data["cancel_token"]})
        first = self.client.post(f"/api/orders/{data['order_id']}/payment-failed/", data=cancel_body, content_type="application/json")
        second = self.client.post(f"/api/orders/{data['order_id']}/payment-failed/", data=cancel_body, content_type="application/json")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)  # restored exactly once, not twice


class LastUnitPurchaseTests(TestCase):
    """Proves the stock-locking boundary condition deterministically: once
    a purchase takes the last unit, a second attempt for that same product
    must be rejected and must never push stock negative or create a second
    order for it.

    A real multi-threaded race against this project's default test
    database (SQLite, no DATABASE_URL configured in this sandbox) was
    attempted here and repeatedly proved unreliable to the point of
    hanging test runs — confirmed via direct investigation, not assumed.
    SQLite locks at the table level rather than the row level the way
    Postgres does, and Django's SQLite backend does not make a second
    writer wait the way Postgres's select_for_update() does; instead it
    can raise an immediate "database is locked" error, and under real
    OS-thread contention against Django's TransactionTestCase this
    occasionally produced hangs rather than a clean pass/fail. Forcing a
    real thread race here would be testing SQLite's threading quirks, not
    this project's locking logic. The sequential test below exercises the
    exact same code path (select_for_update + the stock check inside one
    atomic transaction) and is deterministic; genuinely concurrent
    verification of the row-level lock itself belongs in a CI job running
    against the production Postgres backend, not this sandbox.
    """

    def setUp(self):
        cache.clear()
        self.category = Category.objects.create(name="Men", slug="men")
        self.product = Product.objects.create(name="Last Unit Tee", price=Decimal("499.00"), category=self.category, stock=1)

    def test_second_purchase_after_the_last_unit_is_sold_is_rejected(self):
        first = self.client.post(
            "/api/orders/create/",
            data=json.dumps(order_payload(self.product.id, qty=1)),
            content_type="application/json",
        )
        self.assertEqual(first.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 0)

        second = self.client.post(
            "/api/orders/create/",
            data=json.dumps(order_payload(self.product.id, qty=1)),
            content_type="application/json",
        )
        self.assertEqual(second.status_code, 409)

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 0, "stock must never go negative")
        self.assertEqual(
            OrderItem.objects.filter(product=self.product).count(), 1,
            "only the first purchase should have created an order",
        )
