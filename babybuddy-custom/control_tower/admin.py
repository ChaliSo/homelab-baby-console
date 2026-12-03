import logging

from django.contrib import admin
from django.contrib import messages
from django.core.exceptions import SuspiciousFileOperation
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.html import format_html

from control_tower.forms import MemoryPhotoAdminForm
from control_tower.models import MemoryPhoto
from control_tower.services.sleep_service import close_stale_sleep_timers

logger = logging.getLogger(__name__)


@admin.register(MemoryPhoto)
class MemoryPhotoAdmin(admin.ModelAdmin):
    form = MemoryPhotoAdminForm
    list_display = ("thumbnail", "baby", "caption", "captured_at", "is_active", "sort_order")
    list_editable = ("is_active", "sort_order")
    list_filter = ("baby", "is_active")
    search_fields = ("caption", "baby__first_name", "baby__last_name")
    fields = ("baby", "image", "captured_at", "caption", "is_active", "sort_order", "focal_x", "focal_y")
    actions = ("enable_photos", "disable_photos")

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        """Keep NAS storage failures out of Django's technical 500 page."""
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except (OSError, SuspiciousFileOperation) as exc:
            logger.exception("Memory photo upload failed while writing media storage")
            self.message_user(
                request,
                "照片上传失败：NAS 媒体目录暂时不可写，请检查存储挂载和权限。",
                level=messages.ERROR,
            )
            return redirect(request.path)

    @admin.display(description="Preview")
    def thumbnail(self, obj):
        if not obj.image:
            return "—"
        return format_html(
            '<img src="{}" style="width:72px;height:48px;object-fit:cover;border-radius:6px" />',
            reverse("control_tower:family-media", kwargs={"path": obj.image.name}),
        )

    @admin.action(description="Enable selected memory photos")
    def enable_photos(self, request, queryset):
        queryset.update(is_active=True)

    @admin.action(description="Disable selected memory photos")
    def disable_photos(self, request, queryset):
        queryset.update(is_active=False)


@admin.action(description="Close stale control-tower sleep timers")
def close_stale_timers_action(modeladmin, request, queryset):
    close_stale_sleep_timers(queryset=queryset)
