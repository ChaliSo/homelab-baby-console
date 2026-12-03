from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework.authtoken.models import Token

from babybuddy.models import RouterConfig
from core.models import Child


class Hbl02IntegrationSeedTestCase(TestCase):
    @patch.dict("os.environ", {"HBL02_BABY_BUDDY_TOKEN": "hbl02-test-token"})
    def test_seed_is_idempotent(self):
        call_command("seed_hbl02_integration", verbosity=0)
        call_command("seed_hbl02_integration", verbosity=0)

        user = get_user_model().objects.get(username="hbl02-integration")
        child = Child.objects.get(first_name="HBL02", last_name="Integration")
        self.assertEqual(child.pk, 1)
        self.assertEqual(user.settings.timezone, "Asia/Shanghai")
        self.assertTrue(user.is_superuser)
        self.assertEqual(Token.objects.get(user=user).key, "hbl02-test-token")
        self.assertEqual(Token.objects.filter(user=user).count(), 1)
        self.assertEqual(RouterConfig.load().revisions.count(), 1)
        self.assertIsNotNone(RouterConfig.load().published_revision)
