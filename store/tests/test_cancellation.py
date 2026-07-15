import json
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.signing import TimestampSigner
from django.test import TestCase

from store.models import Category, Order, OrderItem, Product, ShippingAddress
from store.views import CANCEL_TOKEN_SALT


def order_payload(product_id, qty=1):
    return {
        "items": [{"product_id": product_id, "qty": qty, "size": "M", "color": "Black"}],
        "shipping": {
            "full_name": "Jane Doe", "email": "jane@example.com", "phone": "9999999999",
            "address": "123 Main St", "city": "Pune", "pincode": "411001",
        },
        "payment_method": "cod",
    }


class CancellationAuthorizationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.category = Category.objects.create(name="Men", slug="men")
        self.product = Product.objects.create(name="Test Tee", price=Decimal("499.00"), category=self.category, stock=5)
        self.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", password="ownerpass123")
        self.other_user = User.objects.create_user(username="other@example.com", email="other@example.com", password="otherpass123")

    def _create_order_as(self, client):
        res = client.post(
            "/api/orders/create/",
            data=json.dumps(order_payload(self.product.id, qty=1)),
            content_type="application/json",
        )
        return res.json()

    def test_owner_can_cancel_their_own_order(self):
        self.client.login(username="owner@example.com", password="ownerpass123")
        data = self._create_order_as(self.client)

        res = self.client.post(f"/api/orders/{data['order_id']}/payment-failed/", content_type="application/json")
        self.assertEqual(res.status_code, 200)

    def test_different_authenticated_user_is_forbidden(self):
        self.client.login(username="owner@example.com", password="ownerpass123")
        data = self._create_order_as(self.client)
        self.client.logout()

        self.client.login(username="other@example.com", password="otherpass123")
        res = self.client.post(f"/api/orders/{data['order_id']}/payment-failed/", content_type="application/json")
        self.assertEqual(res.status_code, 403)

    def test_guest_with_valid_cancel_token_succeeds(self):
        data = self._create_order_as(self.client)  # anonymous/guest checkout

        res = self.client.post(
            f"/api/orders/{data['order_id']}/payment-failed/",
            data=json.dumps({"cancel_token": data["cancel_token"]}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)

    def test_guest_with_missing_token_is_forbidden(self):
        data = self._create_order_as(self.client)

        res = self.client.post(f"/api/orders/{data['order_id']}/payment-failed/", content_type="application/json")
        self.assertEqual(res.status_code, 403)

    def test_guest_with_invalid_token_is_forbidden(self):
        data = self._create_order_as(self.client)

        res = self.client.post(
            f"/api/orders/{data['order_id']}/payment-failed/",
            data=json.dumps({"cancel_token": "not-a-real-token"}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 403)

    def test_token_for_a_different_order_is_rejected(self):
        data_a = self._create_order_as(self.client)
        data_b = self._create_order_as(self.client)

        # Try to cancel order B using order A's token.
        res = self.client.post(
            f"/api/orders/{data_b['order_id']}/payment-failed/",
            data=json.dumps({"cancel_token": data_a["cancel_token"]}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 403)

    def test_paid_order_cannot_be_cancelled(self):
        data = self._create_order_as(self.client)
        order = Order.objects.get(id=data["order_id"])
        order.payment_status = "paid"
        order.save(update_fields=["payment_status"])

        res = self.client.post(
            f"/api/orders/{data['order_id']}/payment-failed/",
            data=json.dumps({"cancel_token": data["cancel_token"]}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 400)

    def test_repeated_cancellation_is_idempotent(self):
        data = self._create_order_as(self.client)
        body = json.dumps({"cancel_token": data["cancel_token"]})

        first = self.client.post(f"/api/orders/{data['order_id']}/payment-failed/", data=body, content_type="application/json")
        second = self.client.post(f"/api/orders/{data['order_id']}/payment-failed/", data=body, content_type="application/json")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)  # restored exactly once
