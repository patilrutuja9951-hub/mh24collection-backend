import time

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings

from store.throttling import rate_limit


class SignupTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_signup_success(self):
        res = self.client.post(
            "/api/signup/",
            data={"name": "Test User", "email": "new@example.com", "password": "longenough123"},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(User.objects.filter(username="new@example.com").exists())

    def test_signup_duplicate_email_rejected(self):
        User.objects.create_user(username="dupe@example.com", email="dupe@example.com", password="longenough123")
        res = self.client.post(
            "/api/signup/",
            data={"name": "Test User", "email": "dupe@example.com", "password": "longenough123"},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 400)

    def test_signup_weak_password_rejected(self):
        res = self.client.post(
            "/api/signup/",
            data={"name": "Test User", "email": "weak@example.com", "password": "short"},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertFalse(User.objects.filter(username="weak@example.com").exists())

    def test_signup_missing_fields_rejected(self):
        res = self.client.post(
            "/api/signup/",
            data={"name": "", "email": "", "password": ""},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 400)


class LoginLogoutTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username="user@example.com", email="user@example.com", password="correctpass123")

    def test_login_success(self):
        res = self.client.post(
            "/api/login/",
            data={"email": "user@example.com", "password": "correctpass123"},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)

    def test_login_invalid_credentials_rejected(self):
        res = self.client.post(
            "/api/login/",
            data={"email": "user@example.com", "password": "wrongpassword"},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 401)

    def test_logout_clears_session(self):
        self.client.post(
            "/api/login/",
            data={"email": "user@example.com", "password": "correctpass123"},
            content_type="application/json",
        )
        me_res = self.client.get("/api/me/")
        self.assertEqual(me_res.status_code, 200)

        self.client.post("/api/logout/", content_type="application/json")
        me_res_after = self.client.get("/api/me/")
        self.assertEqual(me_res_after.status_code, 401)


class CsrfEnforcementTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_post_without_csrf_token_is_rejected(self):
        strict_client = Client(enforce_csrf_checks=True)
        res = strict_client.post(
            "/api/signup/",
            data={"name": "X", "email": "csrf-test@example.com", "password": "longenough123"},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 403)
        self.assertFalse(User.objects.filter(username="csrf-test@example.com").exists())

    def test_post_with_csrf_token_succeeds(self):
        strict_client = Client(enforce_csrf_checks=True)
        strict_client.get("/api/csrf/")
        csrf_token = strict_client.cookies["csrftoken"].value

        res = strict_client.post(
            "/api/signup/",
            data={"name": "X", "email": "csrf-ok@example.com", "password": "longenough123"},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(res.status_code, 200)


class RateLimitEndpointTests(TestCase):
    """login_view is decorated with @rate_limit("login", limit=10, window_seconds=900) —
    confirm the decorator is actually wired in, without waiting 15 real minutes."""

    def setUp(self):
        cache.clear()
        User.objects.create_user(username="rl@example.com", email="rl@example.com", password="correctpass123")

    def test_excessive_login_attempts_are_blocked(self):
        for _ in range(10):
            res = self.client.post(
                "/api/login/",
                data={"email": "rl@example.com", "password": "wrongpassword"},
                content_type="application/json",
            )
            self.assertEqual(res.status_code, 401)

        blocked = self.client.post(
            "/api/login/",
            data={"email": "rl@example.com", "password": "wrongpassword"},
            content_type="application/json",
        )
        self.assertEqual(blocked.status_code, 429)

    def test_legitimate_login_within_limit_still_succeeds(self):
        res = self.client.post(
            "/api/login/",
            data={"email": "rl@example.com", "password": "correctpass123"},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)


class ThrottleDecoratorUnitTests(TestCase):
    """Exercises the throttling.py decorator directly (fast, short window)
    rather than through a real endpoint, to prove counters actually expire."""

    def setUp(self):
        cache.clear()

    def test_counter_expires_after_window(self):
        from django.http import HttpResponse
        from django.test import RequestFactory

        @rate_limit("unit-test", limit=1, window_seconds=1)
        def dummy_view(request):
            return HttpResponse("ok")

        rf = RequestFactory()
        request = rf.get("/dummy/")
        request.META["REMOTE_ADDR"] = "127.0.0.1"

        first = dummy_view(request)
        self.assertEqual(first.status_code, 200)

        second = dummy_view(request)
        self.assertEqual(second.status_code, 429)

        time.sleep(1.2)

        third = dummy_view(request)
        self.assertEqual(third.status_code, 200)
