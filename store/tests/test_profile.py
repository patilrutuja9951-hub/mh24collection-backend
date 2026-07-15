import json

from django.contrib.auth.models import User
from django.test import TestCase

from store.models import UserProfile


class ProfileUpdateTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="profile@example.com", email="profile@example.com",
            password="profilepass123", first_name="Original Name",
        )

    def test_update_requires_authentication(self):
        res = self.client.patch(
            "/api/profile/",
            data=json.dumps({"name": "New Name"}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 401)

    def test_authenticated_update_persists(self):
        self.client.login(username="profile@example.com", password="profilepass123")

        res = self.client.patch(
            "/api/profile/",
            data=json.dumps({"name": "Updated Name", "phone": "9998887777", "address": "42 Test Ave"}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)

        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Updated Name")
        profile = UserProfile.objects.get(user=self.user)
        self.assertEqual(profile.phone, "9998887777")
        self.assertEqual(profile.address, "42 Test Ave")

    def test_missing_name_is_rejected(self):
        self.client.login(username="profile@example.com", password="profilepass123")
        res = self.client.patch(
            "/api/profile/",
            data=json.dumps({"name": "", "phone": "123"}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 400)
