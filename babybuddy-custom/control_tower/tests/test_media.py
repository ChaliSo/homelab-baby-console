import tempfile
from datetime import date

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import resolve, reverse

from core.models import Child


class FamilyMediaTests(TestCase):
    def setUp(self):
        self.media_directory = tempfile.TemporaryDirectory()
        self.settings_override = override_settings(MEDIA_ROOT=self.media_directory.name)
        self.settings_override.enable()
        self.user = get_user_model().objects.create_user(
            username="family-media-user", password="test-password"
        )
        self.child = Child.objects.create(
            first_name="Photo",
            birth_date=date(2025, 1, 1),
            picture=SimpleUploadedFile(
                "avatar.png",
                (
                    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
                    b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
                    b"\x00\x00\x00\x1f\x15\xc4\x89"
                ),
                content_type="image/png",
            ),
        )

    def tearDown(self):
        self.settings_override.disable()
        self.media_directory.cleanup()

    def test_family_media_requires_login_and_serves_child_picture(self):
        url = reverse(
            "control_tower:family-media", kwargs={"path": self.child.picture.name}
        )
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.user)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")

    def test_memory_settings_route_is_not_captured_by_dbsettings(self):
        match = resolve("/settings/memory/")
        self.assertEqual(match.view_name, "control_tower:memory-photos")
