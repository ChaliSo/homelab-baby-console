import os
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from rest_framework.authtoken.models import Token

from babybuddy.models import RouterConfig
from core.models import Child


class Command(BaseCommand):
    help = "Create deterministic, non-production data for the HBL-02 compose profile."

    @transaction.atomic
    def handle(self, *args, **options):
        del args, options
        token = os.environ.get("HBL02_BABY_BUDDY_TOKEN", "")
        if not token or len(token) > 40:
            raise CommandError("HBL02_BABY_BUDDY_TOKEN must contain 1-40 characters")

        user_model = get_user_model()
        user, _ = user_model.objects.get_or_create(
            username="hbl02-integration",
            defaults={"is_staff": True, "is_superuser": True},
        )
        user.is_staff = True
        user.is_superuser = True
        user.set_unusable_password()
        user.save(update_fields=["is_staff", "is_superuser", "password"])
        user.settings.timezone = "Asia/Shanghai"
        user.settings.save(update_fields=["timezone"])

        child, _ = Child.objects.get_or_create(
            first_name="HBL02",
            last_name="Integration",
            defaults={
                "birth_date": timezone.localdate() - timedelta(days=100),
            },
        )
        if child.pk != 1:
            raise CommandError(
                "HBL-02 requires a clean Baby Buddy volume so the integration child has id=1"
            )

        Token.objects.filter(user=user).delete()
        Token.objects.create(key=token, user=user)
        router_config = RouterConfig.load()
        if router_config.published_revision is None:
            router_config.updated_by = user
            router_config.publish(user)
        self.stdout.write(
            self.style.SUCCESS(
                f"HBL-02 seed ready: child_id={child.pk}, timezone={user.settings.timezone}"
            )
        )
