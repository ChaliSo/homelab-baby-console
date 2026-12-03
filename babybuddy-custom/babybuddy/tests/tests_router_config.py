from copy import deepcopy

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from rest_framework.authtoken.models import Token

from babybuddy.models import RouterAuditEvent, RouterConfig
from babybuddy.router_config import DEFAULT_ROUTER_PAYLOAD, simulate_router, validate_router_payload


class RouterConfigTestCase(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="router-admin", password="test-password", is_staff=True
        )
        self.viewer = get_user_model().objects.create_user(
            username="router-viewer", password="test-password"
        )
        self.caregiver = get_user_model().objects.create_user(
            username="router-caregiver", password="test-password"
        )
        self.client = Client()

    def test_schema_rejects_conflicts_and_unsafe_targets(self):
        conflict = deepcopy(DEFAULT_ROUTER_PAYLOAD)
        conflict["routes"].append(deepcopy(conflict["routes"][0]))
        conflict["routes"][-1]["name"] = "duplicate"
        with self.assertRaises(ValidationError):
            validate_router_payload(conflict)

        unsafe = deepcopy(DEFAULT_ROUTER_PAYLOAD)
        unsafe["routes"][0]["target"] = "shell"
        with self.assertRaises(ValidationError):
            validate_router_payload(unsafe)

        unsafe_agent = deepcopy(DEFAULT_ROUTER_PAYLOAD)
        unsafe_agent["agents"][0]["provider"] = "/bin/sh"
        with self.assertRaises(ValidationError):
            validate_router_payload(unsafe_agent)

    def test_simulation_is_deterministic(self):
        result = simulate_router(DEFAULT_ROUTER_PAYLOAD, " 今天 奶量 ")
        self.assertEqual(result["route"], "today-feedings")
        self.assertEqual(result["target"], "today_feedings")

    def test_optional_agent_providers_share_the_same_config_contract(self):
        for provider in ("antigravity", "openclaw", "hermes"):
            payload = deepcopy(DEFAULT_ROUTER_PAYLOAD)
            payload["agents"][0].update({"provider": provider, "enabled": True})
            self.assertEqual(
                validate_router_payload(payload)["agents"][0]["provider"],
                provider,
            )

    def test_admin_can_save_simulate_publish_and_rollback(self):
        self.client.force_login(self.admin)
        page = self.client.get("/settings/router/")
        self.assertEqual(page.status_code, 200)
        for section in ("消息来源", "家庭助手", "自动处理", "高级设置"):
            self.assertContains(page, section)

        payload = deepcopy(DEFAULT_ROUTER_PAYLOAD)
        payload["routes"][0]["pattern"] = "今日奶量"
        encoded = __import__("json").dumps(payload)

        simulated = self.client.post(
            "/settings/router/",
            {"action": "simulate", "draft_payload": encoded, "simulation_text": "今日奶量"},
        )
        self.assertEqual(simulated.status_code, 200)
        self.assertContains(simulated, "today-feedings")

        published = self.client.post(
            "/settings/router/", {"action": "publish", "draft_payload": encoded}
        )
        self.assertEqual(published.status_code, 302)
        config = RouterConfig.load()
        first = config.published_revision
        self.assertEqual(first.number, 1)

        payload["routes"][0]["pattern"] = "今天喝奶"
        self.client.post(
            "/settings/router/",
            {"action": "publish", "draft_payload": __import__("json").dumps(payload)},
        )
        config.refresh_from_db()
        self.assertEqual(config.published_revision.number, 2)

        rolled_back = self.client.post(
            "/settings/router/", {"action": "rollback", "revision_id": first.pk}
        )
        self.assertEqual(rolled_back.status_code, 302)
        config.refresh_from_db()
        self.assertEqual(config.published_revision_id, first.pk)
        self.assertEqual(config.draft_payload, first.payload)

    def test_admin_can_manage_channels_and_agent_authorization(self):
        self.client.force_login(self.admin)

        added = self.client.post(
            "/settings/router/",
            {
                "action": "channel_add",
                "name": "family-wechat",
                "kind": "ilink",
                "enabled": "on",
            },
        )
        self.assertEqual(added.status_code, 302)
        config = RouterConfig.load()
        channel = next(
            item
            for item in config.draft_payload["channels"]
            if item["name"] == "family-wechat"
        )
        self.assertEqual(channel["kind"], "ilink")
        self.assertTrue(channel["enabled"])
        self.assertIsNotNone(config.published_revision)

        authorized = self.client.post(
            "/settings/router/",
            {
                "action": "agent_update",
                "item_name": "default",
                "provider": "openclaw",
                "enabled": "on",
            },
        )
        self.assertEqual(authorized.status_code, 302)
        config.refresh_from_db()
        agent = config.draft_payload["agents"][0]
        self.assertEqual(agent["provider"], "openclaw")
        self.assertTrue(agent["enabled"])
        self.assertEqual(config.published_revision.number, 2)

    def test_conflicting_draft_cannot_be_published(self):
        self.client.force_login(self.admin)
        payload = deepcopy(DEFAULT_ROUTER_PAYLOAD)
        payload["routes"].append(deepcopy(payload["routes"][0]))
        payload["routes"][-1]["name"] = "conflict"
        response = self.client.post(
            "/settings/router/",
            {"action": "publish", "draft_payload": __import__("json").dumps(payload)},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(RouterConfig.load().revisions.count(), 0)

    def test_caregiver_and_viewer_cannot_edit(self):
        for user in (self.caregiver, self.viewer):
            self.client.force_login(user)
            self.assertEqual(self.client.get("/settings/router/").status_code, 403)
            self.assertEqual(
                self.client.post(
                    "/settings/router/",
                    {
                        "action": "publish",
                        "draft_payload": __import__("json").dumps(DEFAULT_ROUTER_PAYLOAD),
                    },
                ).status_code,
                403,
            )

    def test_revision_and_audit_are_immutable(self):
        config = RouterConfig.load()
        config.updated_by = self.admin
        revision = config.publish(self.admin)
        revision.payload = {}
        with self.assertRaises(ValidationError):
            revision.save()
        event = RouterAuditEvent.objects.first()
        event.action = "changed"
        with self.assertRaises(ValidationError):
            event.save()

    def test_published_api_is_authenticated_and_read_only(self):
        config = RouterConfig.load()
        config.updated_by = self.admin
        revision = config.publish(self.admin)
        token = Token.objects.create(user=self.admin)

        self.assertEqual(
            self.client.get("/api/router-config/published/").status_code, 403
        )
        response = self.client.get(
            "/api/router-config/published/",
            HTTP_AUTHORIZATION=f"Token {token.key}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["revision"], revision.number)
        self.assertEqual(response.json()["checksum"], revision.checksum)
        self.assertEqual(
            self.client.post(
                "/api/router-config/published/",
                data={},
                HTTP_AUTHORIZATION=f"Token {token.key}",
            ).status_code,
            405,
        )

    def test_router_publish_requires_csrf_and_has_no_side_effect(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        response = csrf_client.post(
            "/settings/router/",
            {
                "action": "publish",
                "draft_payload": __import__("json").dumps(DEFAULT_ROUTER_PAYLOAD),
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(RouterConfig.load().revisions.count(), 0)
