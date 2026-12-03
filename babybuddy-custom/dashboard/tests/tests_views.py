# -*- coding: utf-8 -*-
import importlib
from zoneinfo import ZoneInfo

from django.apps import apps
from django.test import TestCase, override_settings
from django.test import Client as HttpClient
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone

from faker import Faker

from core.models import (
    Child,
    DiaperChange,
    Feeding,
    FoodCatalogItem,
    FoodReaction,
    Medication,
    SolidFoodDetail,
    SolidFoodItem,
)


class ViewsTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super(ViewsTestCase, cls).setUpClass()
        fake = Faker()
        call_command("migrate", verbosity=0)

        cls.c = HttpClient()

        fake_user = fake.simple_profile()
        cls.credentials = {
            "username": fake_user["username"],
            "password": fake.password(),
        }
        cls.user = get_user_model().objects.create_user(
            is_superuser=True, **cls.credentials
        )

        cls.c.login(**cls.credentials)

    def test_dashboard_views(self):
        page = self.c.get("/dashboard/")
        self.assertEqual(page.url, "/welcome/")

        call_command("fake", verbosity=0, children=1, days=1)
        child = Child.objects.first()
        page = self.c.get("/dashboard/")
        self.assertEqual(page.url, "/children/{}/dashboard/".format(child.slug))

        page = self.c.get("/dashboard/")
        self.assertEqual(page.url, "/children/{}/dashboard/".format(child.slug))
        # Test the actual child dashboard (including cards).
        # TODO: Test cards more granularly.
        page = self.c.get("/children/{}/dashboard/".format(child.slug))
        self.assertEqual(page.status_code, 200)

        Child.objects.create(
            first_name="Second", last_name="Child", birth_date="2000-01-01"
        )
        page = self.c.get("/dashboard/")
        self.assertEqual(page.status_code, 200)


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
)
class QuickRecordViewsTestCase(TestCase):
    def setUp(self):
        call_command("migrate", verbosity=0)
        self.user = get_user_model().objects.create_user(
            username="quick-record", password="password", is_superuser=True
        )
        self.client.login(username="quick-record", password="password")
        self.child = Child.objects.create(
            first_name="Quick",
            last_name="Record",
            birth_date=timezone.localdate(),
        )
        self.url = "/children/{}/dashboard/quick/record/".format(self.child.slug)

    def test_dashboard_uses_dialog_launchers(self):
        response = self.client.get(
            "/children/{}/dashboard/".format(self.child.slug)
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-quick-record-open="solid_food"')
        self.assertContains(response, 'data-quick-record-dialog="milk"')
        self.assertContains(response, 'data-quick-record-dialog="supplement"')
        self.assertContains(response, "粥水与米糊可以一起选")
        self.assertContains(response, "本餐搭配")
        self.assertContains(response, 'name="new_food_names"')
        self.assertContains(response, 'name="time" value="')
        self.assertNotContains(response, "getTimezoneOffset()")
        self.assertEqual(response.content.count(b" data-quick-record-form>"), 4)
        self.assertEqual(response.content.count(b'role="alert"'), 4)
        self.assertEqual(response.content.count(b' aria-labelledby="quick-record-'), 4)
        self.assertEqual(response.content.count(b'<h2 id="quick-record-'), 4)
        self.assertNotContains(response, 'event.key !== "Enter"')
        self.assertContains(response, 'button.setAttribute("aria-pressed", "false")')
        self.assertContains(
            response, "babybuddy/js/control_tower_dashboard.js"
        )
        self.assertContains(
            response, "babybuddy/js/control_tower_sleep_focus_edit.js"
        )
        self.assertContains(response, "输入已保留，请检查后重试。")

    def test_saved_shortcuts_do_not_replace_primary_categories(self):
        self.user.settings.quick_actions = [
            {
                "id": "milk-170",
                "kind": "formula",
                "label": "170 ml 奶",
                "value": "170",
            },
            {
                "id": "wet",
                "kind": "wet_diaper",
                "label": "尿片",
                "value": "",
            },
        ]
        self.user.settings.save(update_fields=["quick_actions"])
        response = self.client.get(
            "/children/{}/dashboard/".format(self.child.slug)
        )
        for kind in ("milk", "diaper", "supplement", "solid_food"):
            self.assertContains(
                response,
                'class="dashboard-quick-action dashboard-quick-action--{}"'.format(
                    kind
                ),
                count=1,
            )
        self.assertContains(response, ">喝奶<")
        self.assertContains(response, ">尿片<")
        self.assertContains(response, ">保健品<")
        self.assertContains(response, ">辅食<")
        self.assertNotContains(response, 'data-preset-amount="170"')
        self.assertNotContains(response, 'data-preset-diaper-type="wet"')

    def test_read_only_user_cannot_create_quick_records(self):
        read_only = get_user_model().objects.create_user(
            username="read-only", password="password"
        )
        self.client.force_login(read_only)
        response = self.client.post(
            self.url,
            {
                "record_type": "milk",
                "amount": "180",
                "amount_unit": "ml",
                "feeding_type": "formula",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Feeding.objects.filter(child=self.child).exists())

    def test_milk_quick_record(self):
        response = self.client.post(
            self.url,
            {
                "record_type": "milk",
                "amount": "180",
                "feeding_type": "formula",
            },
        )
        self.assertEqual(response.status_code, 302)
        feeding = Feeding.objects.get(child=self.child)
        self.assertEqual(feeding.amount, 180)
        self.assertEqual(feeding.amount_unit, "ml")
        self.assertEqual(feeding.type, "formula")

    def test_ajax_milk_quick_record_can_be_undone(self):
        response = self.client.post(
            self.url,
            {
                "record_type": "milk",
                "amount": "180",
                "feeding_type": "formula",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["message"], "奶量已记录。")
        self.assertTrue(Feeding.objects.filter(child=self.child).exists())

        undo = self.client.post(
            payload["undo_url"],
            {"token": payload["undo_token"]},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(undo.status_code, 200)
        self.assertFalse(Feeding.objects.filter(child=self.child).exists())

    def test_milk_quick_record_uses_account_timezone(self):
        self.user.settings.timezone = "Asia/Shanghai"
        self.user.settings.save(update_fields=["timezone"])
        response = self.client.post(
            self.url,
            {
                "record_type": "milk",
                "amount": "150",
                "amount_unit": "ml",
                "feeding_type": "formula",
                "time": "2026-07-29T00:30",
            },
        )
        self.assertEqual(response.status_code, 302)
        feeding = Feeding.objects.get(child=self.child)
        self.assertEqual(
            feeding.start.astimezone(ZoneInfo("Asia/Shanghai")).strftime(
                "%Y-%m-%dT%H:%M"
            ),
            "2026-07-29T00:30",
        )
        self.assertEqual(
            feeding.start.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M"),
            "2026-07-28T16:30",
        )

    def test_solid_food_quick_record_with_new_catalog_item(self):
        vegetable = FoodCatalogItem.objects.get(name="番茄")
        response = self.client.post(
            self.url,
            {
                "record_type": "solid_food",
                "total_amount_g": "55",
                "item_ids": [str(vegetable.id)],
                "new_protein": "鸡胸肉",
                "new_staple": "宝宝面",
            },
        )
        self.assertEqual(response.status_code, 302)
        detail = SolidFoodDetail.objects.get(feeding__child=self.child)
        self.assertEqual(detail.total_amount_g, 55)
        self.assertEqual(
            set(detail.items.values_list("catalog_item__name", flat=True)),
            {"番茄", "鸡胸肉", "宝宝面"},
        )
        self.assertEqual(detail.feeding.amount, None)

    def test_solid_food_quick_record_keeps_multiple_foods_in_one_meal(self):
        response = self.client.post(
            self.url,
            {
                "record_type": "solid_food",
                "total_amount_g": "65",
                "new_food_names": "粥水、米糊",
                "new_food_category": "staple",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            Feeding.objects.filter(child=self.child, type="solid food").count(), 1
        )
        detail = SolidFoodDetail.objects.get(feeding__child=self.child)
        self.assertEqual(detail.items.count(), 2)
        self.assertEqual(
            list(
                detail.items.order_by("position").values_list(
                    "catalog_item__name", flat=True
                )
            ),
            ["粥水", "米糊"],
        )
        self.assertFalse(detail.feeding.notes)
        self.assertEqual(detail.raw_text, "")

    def test_solid_food_quick_record_resolves_catalog_alias(self):
        canonical = FoodCatalogItem.objects.get(name="高铁米粉")
        canonical.aliases = ["米粉"]
        canonical.save(update_fields=["aliases"])

        response = self.client.post(
            self.url,
            {
                "record_type": "solid_food",
                "total_amount_g": "35",
                "new_food_names": "米粉",
                "new_food_category": "staple",
            },
        )

        self.assertEqual(response.status_code, 302)
        detail = SolidFoodDetail.objects.get(feeding__child=self.child)
        self.assertEqual(
            list(detail.items.values_list("catalog_item__name", flat=True)),
            ["高铁米粉"],
        )
        self.assertFalse(FoodCatalogItem.objects.filter(name="米粉").exists())

    def test_rice_flour_alias_migration_merges_history_and_reactions(self):
        canonical = FoodCatalogItem.objects.get(name="高铁米粉")
        canonical.aliases = []
        canonical.save(update_fields=["aliases"])
        source = FoodCatalogItem.objects.create(
            name="米粉",
            category=FoodCatalogItem.CATEGORY_STAPLE,
        )
        feeding = Feeding.objects.create(
            child=self.child,
            start=timezone.localtime(),
            end=timezone.localtime(),
            type="solid food",
            method="parent fed",
        )
        detail = SolidFoodDetail.objects.create(feeding=feeding, total_amount_g=35)
        SolidFoodItem.objects.create(
            detail=detail,
            catalog_item=canonical,
            category_snapshot=canonical.category,
            position=0,
        )
        SolidFoodItem.objects.create(
            detail=detail,
            catalog_item=source,
            category_snapshot=source.category,
            amount=35,
            unit="g",
            position=1,
        )
        reaction = FoodReaction.objects.create(
            child=self.child,
            observed_at=timezone.localtime(),
            severity=FoodReaction.SEVERITY_MILD,
        )
        reaction.suspected_items.add(canonical, source)

        migration = importlib.import_module(
            "core.migrations.0041_merge_rice_flour_food_alias"
        )
        migration.merge_rice_flour_food_alias(apps, None)

        canonical.refresh_from_db()
        merged_item = detail.items.get()
        self.assertEqual(canonical.aliases, ["米粉"])
        self.assertFalse(FoodCatalogItem.objects.filter(name="米粉").exists())
        self.assertEqual(merged_item.catalog_item, canonical)
        self.assertEqual(merged_item.amount, 35)
        self.assertEqual(merged_item.unit, "g")
        self.assertEqual(list(reaction.suspected_items.all()), [canonical])

    def test_solid_food_calendar_and_reaction_record(self):
        food = FoodCatalogItem.objects.get(name="米糊")
        feeding = Feeding.objects.create(
            child=self.child,
            start=timezone.localtime(),
            end=timezone.localtime(),
            type="solid food",
            method="parent fed",
        )
        detail = SolidFoodDetail.objects.create(
            feeding=feeding, total_amount_g=40, raw_text=""
        )
        detail.items.create(
            catalog_item=food, category_snapshot="staple", position=0
        )

        page = self.client.get(
            "/solid-food/",
            {"child": self.child.slug, "view": "calendar"},
        )
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "辅食日历")
        self.assertContains(page, "米糊")
        self.assertContains(page, "首次引入")
        self.assertContains(page, 'data-quick-record-open="solid_food"')

        profiles = self.client.get(
            "/solid-food/",
            {"child": self.child.slug, "view": "foods"},
        )
        self.assertContains(profiles, "每页显示 6 种食材")
        self.assertContains(profiles, "data-food-profile-next")

        reactions = self.client.get(
            "/solid-food/",
            {"child": self.child.slug, "view": "reactions"},
        )
        self.assertContains(reactions, "记录新反应")
        self.assertContains(reactions, "data-reaction-dialog")

        reaction = self.client.post(
            "/children/{}/solid-food/reaction/".format(self.child.slug),
            {
                "food_ids": [str(food.pk)],
                "severity": "mild",
                "symptoms": "嘴周发红、皮疹",
                "notes": "停止食用后缓解",
            },
        )
        self.assertEqual(reaction.status_code, 302)
        saved = FoodReaction.objects.get(child=self.child)
        self.assertEqual(saved.symptoms, ["嘴周发红", "皮疹"])
        self.assertEqual(list(saved.suspected_items.all()), [food])

    def test_supplement_and_diaper_quick_records(self):
        supplement_response = self.client.post(
            self.url,
            {
                "record_type": "supplement",
                "name": "维生素D3",
                "dosage": "1",
                "dosage_unit": "capsules",
            },
        )
        diaper_response = self.client.post(
            self.url,
            {"record_type": "diaper", "diaper_type": "mixed"},
        )
        self.assertEqual(supplement_response.status_code, 302)
        self.assertEqual(diaper_response.status_code, 302)
        supplement = Medication.objects.get(child=self.child)
        self.assertEqual(supplement.kind, Medication.KIND_SUPPLEMENT)
        self.assertEqual(supplement.dosage_unit, "capsules")
        diaper = DiaperChange.objects.get(child=self.child)
        self.assertTrue(diaper.wet)
        self.assertTrue(diaper.solid)
