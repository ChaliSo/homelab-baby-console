from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from core.models import Child, DiaperChange, Feeding, Sleep, Timer
from control_tower.forms import MemoryPhotoAdminForm
from control_tower.services.sleep_service import get_active_sleep, start_sleep, stop_sleep, update_sleep_start
from control_tower.models import MemoryPhoto


class ControlTowerSleepTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("parent", password="test-pass", is_superuser=True)
        self.child = Child.objects.create(first_name="宝宝", birth_date=timezone.localdate())

    def test_start_is_idempotent_and_stop_creates_formal_sleep(self):
        first, created = start_sleep(self.child, self.user)
        second, duplicate = start_sleep(self.child, self.user)
        self.assertTrue(created)
        self.assertFalse(duplicate)
        self.assertEqual(first.pk, second.pk)
        record, stopped = stop_sleep(self.child)
        self.assertTrue(stopped)
        self.assertEqual(record.child, self.child)
        self.assertFalse(Timer.objects.filter(pk=first.pk).exists())
        self.assertFalse(stop_sleep(self.child)[1])

    def test_stale_timer_does_not_enter_focus(self):
        timer = Timer.objects.create(child=self.child, user=self.user, name="睡眠", start=timezone.now() - timedelta(hours=17))
        self.assertIsNone(get_active_sleep(self.child))
        self.assertTrue(Timer.objects.filter(pk=timer.pk, active=True).exists())

    def test_active_sleep_start_can_be_corrected_without_stopping(self):
        timer, _ = start_sleep(self.child, self.user)
        corrected_start = timezone.now() - timedelta(minutes=12)
        updated, changed = update_sleep_start(self.child, corrected_start)
        self.assertTrue(changed)
        self.assertEqual(updated.pk, timer.pk)
        self.assertAlmostEqual(updated.start, corrected_start, delta=timedelta(seconds=1))
        self.assertIsNotNone(get_active_sleep(self.child))

    @override_settings(CONTROL_TOWER_API_TOKEN="test-token")
    def test_ha_api_authentication_and_idempotency(self):
        start_url = reverse("control_tower:sleep-start")
        payload = {"baby_id": self.child.pk}
        self.assertEqual(self.client.post(start_url, data=payload, content_type="application/json").status_code, 401)
        headers = {"HTTP_AUTHORIZATION": "Bearer test-token"}
        self.assertEqual(self.client.post(start_url, data=payload, content_type="application/json", **headers).status_code, 201)
        self.assertEqual(self.client.post(start_url, data=payload, content_type="application/json", **headers).status_code, 200)
        stop = self.client.post(reverse("control_tower:sleep-stop"), data=payload, content_type="application/json", **headers)
        self.assertTrue(stop.json()["stopped"])
        self.assertFalse(self.client.post(reverse("control_tower:sleep-stop"), data=payload, content_type="application/json", **headers).json()["stopped"])

    def test_night_records_do_not_stop_sleep(self):
        start_sleep(self.child, self.user)
        self.client.force_login(self.user)
        self.client.post(reverse("control_tower:night-feeding", args=[self.child.slug]), data={"amount": 180}, content_type="application/json")
        self.client.post(reverse("control_tower:night-diaper", args=[self.child.slug]), data={"kind": "wet"}, content_type="application/json")
        self.assertEqual(Feeding.objects.filter(child=self.child).count(), 1)
        self.assertEqual(DiaperChange.objects.filter(child=self.child).count(), 1)
        self.assertIsNotNone(get_active_sleep(self.child))

    def test_read_only_user_cannot_write_control_tower_records(self):
        read_only = get_user_model().objects.create_user(
            "read-only", password="test-pass"
        )
        self.client.force_login(read_only)
        feeding = self.client.post(
            reverse("control_tower:night-feeding", args=[self.child.slug]),
            data={"amount": 180},
            content_type="application/json",
        )
        sleep = self.client.post(
            reverse("control_tower:dashboard-sleep-start", args=[self.child.slug])
        )
        self.assertEqual(feeding.status_code, 403)
        self.assertEqual(sleep.status_code, 403)
        self.assertFalse(Feeding.objects.filter(child=self.child).exists())
        self.assertFalse(Timer.objects.filter(child=self.child).exists())

    def test_timeline_record_can_be_edited_and_deleted(self):
        feeding = Feeding.objects.create(
            child=self.child,
            start=timezone.now() - timedelta(minutes=8),
            end=timezone.now() - timedelta(minutes=5),
            type="formula",
            method="bottle",
            amount=150,
        )
        self.client.force_login(self.user)
        url = reverse("control_tower:timeline-record", args=[self.child.slug, "feeding", feeding.pk])
        self.assertEqual(self.client.get(url).json()["fields"]["amount"], 150)
        response = self.client.post(url, data={"time": timezone.localtime(feeding.start).strftime("%Y-%m-%dT%H:%M"), "amount": 170, "type": "formula"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        feeding.refresh_from_db()
        self.assertEqual(feeding.amount, 170)
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertFalse(Feeding.objects.filter(pk=feeding.pk).exists())

    def test_memory_photo_formats_and_invalid_files_are_validated(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            for fmt, suffix in (("JPEG", "jpg"), ("PNG", "png"), ("WEBP", "webp")):
                stream = BytesIO()
                Image.new("RGB", (8, 8), "#87b7d9").save(stream, format=fmt)
                photo = MemoryPhoto(baby=self.child, image=ContentFile(stream.getvalue(), name=f"test.{suffix}"))
                photo.full_clean()
                photo.save()
                self.assertTrue(photo.image.storage.exists(photo.image.name))
                path = photo.image.name
                photo.delete()
                photo.image.storage.delete(path)
            invalid = MemoryPhoto(baby=self.child, image=ContentFile(b"not-an-image", name="bad.png"))
            with self.assertRaises(ValidationError):
                invalid.full_clean()

    def test_memory_photo_admin_form_accepts_heic_upload(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            stream = BytesIO()
            Image.new("RGB", (8, 12), "#87b7d9").save(stream, format="HEIF")
            form = MemoryPhotoAdminForm(
                data={
                    "baby": self.child.pk,
                    "caption": "iPhone upload",
                    "is_active": True,
                    "sort_order": 0,
                    "focal_x": 50,
                    "focal_y": 45,
                },
                files={
                    "image": SimpleUploadedFile(
                        "iphone-photo.heic",
                        stream.getvalue(),
                        content_type="image/heic",
                    )
                },
            )

            self.assertTrue(form.is_valid(), form.errors.as_text())
            photo = form.save()
            self.assertTrue(photo.image.name.endswith(".jpg"))
            self.assertTrue(photo.image.storage.exists(photo.image.name))
            path = photo.image.name
            photo.delete()
            photo.image.storage.delete(path)

    def test_memory_photo_heic_is_converted_to_browser_safe_jpeg(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            stream = BytesIO()
            Image.new("RGB", (8, 12), "#87b7d9").save(stream, format="HEIF")
            photo = MemoryPhoto(
                baby=self.child,
                image=ContentFile(stream.getvalue(), name="iphone-photo.heic"),
            )

            photo.full_clean()

            self.assertTrue(photo.image.name.endswith(".jpg"))
            with Image.open(photo.image) as converted:
                self.assertEqual(converted.format, "JPEG")
                self.assertEqual(converted.size, (8, 12))

            photo.save()
            self.assertTrue(photo.image.storage.exists(photo.image.name))
            path = photo.image.name
            photo.delete()
            photo.image.storage.delete(path)
