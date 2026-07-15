import json
from decimal import Decimal
from unittest.mock import MagicMock, patch

import razorpay
from django.core.cache import cache
from django.test import TestCase

from store.models import Category, Order, OrderItem, Product, ShippingAddress


def make_order(razorpay_order_id="order_real123", payment_status="pending", status="pending"):
    category = Category.objects.create(name="Men", slug="men")
    product = Product.objects.create(name="Test Tee", price=Decimal("499.00"), category=category, stock=10)
    shipping = ShippingAddress.objects.create(
        full_name="Jane Doe", email="jane@example.com", phone="9999999999",
        address="123 Main St", city="Pune", pincode="411001",
    )
    order = Order.objects.create(
        shipping_address=shipping, subtotal=Decimal("499.00"), shipping_fee=Decimal("50.00"),
        total=Decimal("549.00"), payment_method="razorpay",
        razorpay_order_id=razorpay_order_id, payment_status=payment_status, status=status,
    )
    OrderItem.objects.create(
        order=order, product=product, product_name=product.name, sku="MH24-00001",
        price_paid=product.price, quantity=1,
    )
    return order


class VerifyPaymentTests(TestCase):
    def setUp(self):
        cache.clear()

    def _mock_client(self, verify_side_effect=None):
        client = MagicMock()
        if verify_side_effect is not None:
            client.utility.verify_payment_signature.side_effect = verify_side_effect
        return client

    @patch("store.views._razorpay_client")
    def test_valid_payment_is_verified(self, mock_get_client):
        order = make_order()
        mock_get_client.return_value = self._mock_client()  # no side effect = success

        res = self.client.post(
            "/api/orders/verify-payment/",
            data=json.dumps({
                "order_id": order.id,
                "razorpay_order_id": order.razorpay_order_id,
                "razorpay_payment_id": "pay_abc123",
                "razorpay_signature": "sig_abc123",
            }),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "paid")
        self.assertEqual(order.status, "paid")

    @patch("store.views._razorpay_client")
    def test_wrong_razorpay_order_id_is_rejected_before_signature_check(self, mock_get_client):
        """The core Fix 1 regression test: a real order was created with
        razorpay_order_id='order_real123'. Submitting a DIFFERENT
        razorpay_order_id (as if replaying a signature from another,
        already-paid order) must be rejected — and must never even reach
        signature verification."""
        order = make_order(razorpay_order_id="order_real123")
        mock_client = self._mock_client()
        mock_get_client.return_value = mock_client

        res = self.client.post(
            "/api/orders/verify-payment/",
            data=json.dumps({
                "order_id": order.id,
                "razorpay_order_id": "order_from_a_different_order",
                "razorpay_payment_id": "pay_from_different_order",
                "razorpay_signature": "sig_from_different_order",
            }),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "pending")
        mock_client.utility.verify_payment_signature.assert_not_called()

    @patch("store.views._razorpay_client")
    def test_invalid_signature_is_rejected(self, mock_get_client):
        order = make_order()
        mock_get_client.return_value = self._mock_client(
            verify_side_effect=razorpay.errors.SignatureVerificationError("bad signature")
        )

        res = self.client.post(
            "/api/orders/verify-payment/",
            data=json.dumps({
                "order_id": order.id,
                "razorpay_order_id": order.razorpay_order_id,
                "razorpay_payment_id": "pay_abc123",
                "razorpay_signature": "sig_tampered",
            }),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "pending")

    def test_missing_payment_id_is_rejected(self):
        order = make_order()
        res = self.client.post(
            "/api/orders/verify-payment/",
            data=json.dumps({
                "order_id": order.id,
                "razorpay_order_id": order.razorpay_order_id,
                "razorpay_payment_id": "",
                "razorpay_signature": "sig_abc123",
            }),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 400)

    def test_missing_razorpay_order_id_is_rejected(self):
        order = make_order()
        res = self.client.post(
            "/api/orders/verify-payment/",
            data=json.dumps({
                "order_id": order.id,
                "razorpay_order_id": "",
                "razorpay_payment_id": "pay_abc123",
                "razorpay_signature": "sig_abc123",
            }),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 400)

    @patch("store.views._razorpay_client")
    def test_duplicate_verification_request_is_idempotent(self, mock_get_client):
        order = make_order()
        mock_client = self._mock_client()
        mock_get_client.return_value = mock_client

        payload = json.dumps({
            "order_id": order.id,
            "razorpay_order_id": order.razorpay_order_id,
            "razorpay_payment_id": "pay_abc123",
            "razorpay_signature": "sig_abc123",
        })

        first = self.client.post("/api/orders/verify-payment/", data=payload, content_type="application/json")
        second = self.client.post("/api/orders/verify-payment/", data=payload, content_type="application/json")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        # The second call short-circuits on the already-paid guard and never
        # re-verifies the signature.
        mock_client.utility.verify_payment_signature.assert_called_once()


class WebhookTests(TestCase):
    def setUp(self):
        cache.clear()

    @patch("store.views._razorpay_client")
    def test_valid_webhook_signature_marks_order_paid(self, mock_get_client):
        order = make_order(razorpay_order_id="order_webhook_1")
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        with self.settings(RAZORPAY_WEBHOOK_SECRET="whsec_test"):
            payload = {
                "event": "payment.captured",
                "payload": {"payment": {"entity": {"id": "pay_webhook_1", "order_id": "order_webhook_1"}}},
            }
            res = self.client.post(
                "/api/razorpay/webhook/",
                data=json.dumps(payload),
                content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE="valid-looking-signature",
            )
        self.assertEqual(res.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "paid")

    @patch("store.views._razorpay_client")
    def test_invalid_webhook_signature_is_rejected(self, mock_get_client):
        order = make_order(razorpay_order_id="order_webhook_2")
        mock_client = MagicMock()
        mock_client.utility.verify_webhook_signature.side_effect = razorpay.errors.SignatureVerificationError("bad")
        mock_get_client.return_value = mock_client

        with self.settings(RAZORPAY_WEBHOOK_SECRET="whsec_test"):
            payload = {
                "event": "payment.captured",
                "payload": {"payment": {"entity": {"id": "pay_webhook_2", "order_id": "order_webhook_2"}}},
            }
            res = self.client.post(
                "/api/razorpay/webhook/",
                data=json.dumps(payload),
                content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE="tampered-signature",
            )
        self.assertEqual(res.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "pending")
