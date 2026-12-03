# -*- coding: utf-8 -*-
import zoneinfo

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext_lazy

from rest_framework.authtoken.models import Token

from babybuddy.router_config import (
    DEFAULT_ROUTER_PAYLOAD,
    payload_checksum,
    validate_router_payload,
)


class Settings(models.Model):
    THEME_CLASSIC = "classic"
    THEME_CALM = "calm"
    THEME_SYSTEM = "system"
    THEME_NIGHT = "night"
    THEME_CHOICES = [
        # Keep the stored values backwards compatible while presenting the
        # three useful choices for the Control Tower.
        (THEME_CLASSIC, _("Auto (08:00–20:00 bright)")),
        (THEME_CALM, _("Bright Baby Mode")),
        (THEME_SYSTEM, _("Auto (08:00–20:00 bright)")),
        (THEME_NIGHT, _("Night")),
    ]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    dashboard_refresh_rate = models.DurationField(
        verbose_name=_("Refresh rate"),
        help_text=_(
            "If supported by browser, the dashboard will only refresh when visible, and also when receiving focus."
        ),
        blank=True,
        null=True,
        default=timezone.timedelta(minutes=1),
        choices=[
            (None, _("disabled")),
            (
                timezone.timedelta(minutes=1),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 1)
                % {"minutes": 1},
            ),
            (
                timezone.timedelta(minutes=2),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 2)
                % {"minutes": 2},
            ),
            (
                timezone.timedelta(minutes=3),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 3)
                % {"minutes": 3},
            ),
            (
                timezone.timedelta(minutes=4),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 4)
                % {"minutes": 4},
            ),
            (
                timezone.timedelta(minutes=5),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 5)
                % {"minutes": 5},
            ),
            (
                timezone.timedelta(minutes=10),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 10)
                % {"minutes": 10},
            ),
            (
                timezone.timedelta(minutes=15),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 15)
                % {"minutes": 15},
            ),
            (
                timezone.timedelta(minutes=30),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 30)
                % {"minutes": 30},
            ),
        ],
    )
    dashboard_hide_empty = models.BooleanField(
        verbose_name=_("Hide Empty Dashboard Cards"), default=False, editable=True
    )
    dashboard_hide_age = models.DurationField(
        verbose_name=_("Hide data older than"),
        help_text=_(
            "This setting controls which data will be shown " "in the dashboard."
        ),
        blank=True,
        null=True,
        default=None,
        choices=[
            (None, _("show all data")),
            (
                timezone.timedelta(days=1),
                ngettext_lazy("%(days)d day", "%(days)d days", 1) % {"days": 1},
            ),
            (
                timezone.timedelta(days=2),
                ngettext_lazy("%(days)d day", "%(days)d days", 2) % {"days": 2},
            ),
            (
                timezone.timedelta(days=3),
                ngettext_lazy("%(days)d day", "%(days)d days", 3) % {"days": 3},
            ),
            (
                timezone.timedelta(weeks=1),
                ngettext_lazy("%(weeks)d week", "%(weeks)d weeks", 1) % {"weeks": 1},
            ),
            (
                timezone.timedelta(weeks=4),
                ngettext_lazy("%(weeks)d week", "%(weeks)d weeks", 4) % {"weeks": 4},
            ),
        ],
    )
    quick_actions = models.JSONField(
        default=list,
        blank=True,
        verbose_name=_("Quick actions"),
        help_text=_("Personal shortcuts shown on a child's dashboard."),
    )
    dashboard_cards = models.JSONField(
        default=list,
        blank=True,
        verbose_name=_("Dashboard cards"),
        help_text=_("Personal card layout shown on a child's dashboard."),
    )
    language = models.CharField(
        choices=settings.LANGUAGES,
        default=settings.LANGUAGE_CODE,
        max_length=255,
        verbose_name=_("Language"),
    )
    theme = models.CharField(
        choices=THEME_CHOICES,
        default=THEME_CLASSIC,
        max_length=16,
        verbose_name=_("Appearance"),
        help_text=_("Choose a bundled theme or follow your device setting."),
    )
    timezone = models.CharField(
        choices=sorted(
            tuple(zip(zoneinfo.available_timezones(), zoneinfo.available_timezones()))
        ),
        default=timezone.get_default_timezone_name(),
        max_length=100,
        verbose_name=_("Timezone"),
    )
    pagination_count = models.PositiveIntegerField(
        choices=[
            (10, _("%(count)d Per Page") % {"count": 10}),
            (25, _("%(count)d Per Page") % {"count": 25}),
            (50, _("%(count)d Per Page") % {"count": 50}),
            (100, _("%(count)d Per Page") % {"count": 100}),
            (250, _("%(count)d Per Page") % {"count": 250}),
            (0, _("Show All")),
        ],
        default=25,
        verbose_name=_("Items Per Page"),
    )

    def __str__(self):
        return str(format_lazy(_("{user}'s Settings"), user=self.user))

    def api_key(self, reset=False):
        """
        Get or create an API key for the associated user.
        :param reset: If True, delete the existing key and create a new one.
        :return: The user's API key.
        """
        if reset:
            Token.objects.get(user=self.user).delete()
        return Token.objects.get_or_create(user=self.user)[0]

    @property
    def dashboard_refresh_rate_milliseconds(self):
        """
        Convert seconds to milliseconds to be used in a Javascript setInterval
        function call.
        :return: the refresh rate in milliseconds or None.
        """
        if self.dashboard_refresh_rate:
            return self.dashboard_refresh_rate.seconds * 1000
        return None


class RouterConfig(models.Model):
    key = models.CharField(max_length=64, unique=True, default="default")
    draft_payload = models.JSONField(default=dict)
    published_revision = models.ForeignKey(
        "RouterRevision",
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def load(cls):
        value, created = cls.objects.get_or_create(
            key="default", defaults={"draft_payload": DEFAULT_ROUTER_PAYLOAD}
        )
        if created:
            value.refresh_from_db()
        return value

    def clean(self):
        self.draft_payload = validate_router_payload(self.draft_payload)

    def save_draft(self, payload, actor):
        with transaction.atomic():
            locked = type(self).objects.select_for_update().get(pk=self.pk)
            locked.draft_payload = validate_router_payload(payload)
            locked.updated_by = actor
            locked.save(update_fields=["draft_payload", "updated_by", "updated_at"])
            RouterAuditEvent.objects.create(
                actor=actor,
                action="draft_saved",
                details={"checksum": payload_checksum(payload)},
            )
            self.draft_payload = locked.draft_payload
            self.updated_by = actor
            self.updated_at = locked.updated_at

    def publish(self, actor):
        with transaction.atomic():
            locked = type(self).objects.select_for_update().get(pk=self.pk)
            payload = validate_router_payload(locked.draft_payload)
            latest = (
                locked.revisions.order_by("-number")
                .values_list("number", flat=True)
                .first()
                or 0
            )
            revision = RouterRevision.objects.create(
                config=locked,
                number=latest + 1,
                payload=payload,
                checksum=payload_checksum(payload),
                created_by=actor,
            )
            locked.published_revision = revision
            locked.updated_by = actor
            locked.save(update_fields=["published_revision", "updated_by", "updated_at"])
            RouterAuditEvent.objects.create(
                actor=actor,
                action="revision_published",
                revision=revision,
                details={"number": revision.number, "checksum": revision.checksum},
            )
            self.published_revision = revision
            self.updated_by = actor
            self.updated_at = locked.updated_at
            return revision

    def rollback(self, revision, actor):
        with transaction.atomic():
            locked = type(self).objects.select_for_update().get(pk=self.pk)
            if revision.config_id != locked.pk:
                raise ValidationError("revision does not belong to this router config")
            locked.draft_payload = revision.payload
            locked.published_revision = revision
            locked.updated_by = actor
            locked.save(
                update_fields=[
                    "draft_payload",
                    "published_revision",
                    "updated_by",
                    "updated_at",
                ]
            )
            RouterAuditEvent.objects.create(
                actor=actor,
                action="revision_rolled_back",
                revision=revision,
                details={"number": revision.number, "checksum": revision.checksum},
            )
            self.draft_payload = locked.draft_payload
            self.published_revision = revision
            self.updated_by = actor
            self.updated_at = locked.updated_at


class RouterRevision(models.Model):
    config = models.ForeignKey(
        RouterConfig, on_delete=models.PROTECT, related_name="revisions"
    )
    number = models.PositiveIntegerField()
    payload = models.JSONField()
    checksum = models.CharField(max_length=64)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["config", "number"], name="babybuddy_router_revision_number"
            )
        ]
        ordering = ["-number"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("router revisions are immutable")
        self.payload = validate_router_payload(self.payload)
        checksum = payload_checksum(self.payload)
        if self.checksum != checksum:
            raise ValidationError("router revision checksum does not match payload")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("router revisions are immutable")


class RouterAuditEvent(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    action = models.CharField(max_length=64)
    revision = models.ForeignKey(
        RouterRevision,
        blank=True,
        null=True,
        on_delete=models.PROTECT,
        related_name="audit_events",
    )
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("router audit events are immutable")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("router audit events are immutable")


@receiver(post_save, sender=get_user_model())
def create_user_settings(sender, instance, created, **kwargs):
    if created:
        Settings.objects.create(user=instance)


@receiver(post_save, sender=get_user_model())
def save_user_settings(sender, instance, **kwargs):
    instance.settings.save()
