import logging
import os
import uuid
from io import BytesIO

from django.core.files.base import ContentFile
from django.core.exceptions import ValidationError
from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

logger = logging.getLogger(__name__)

register_heif_opener()

MEMORY_PHOTO_WEB_FORMATS = {"JPEG", "PNG", "WEBP"}
MEMORY_PHOTO_HEIF_FORMATS = {"HEIC", "HEIF"}


def memory_photo_upload_to(instance, filename):
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
    return "control_tower/memories/{}/{:%Y/%m}/{}.{}".format(
        instance.baby_id, instance.created_at or instance._now(), uuid.uuid4().hex, suffix
    )


class MemoryPhoto(models.Model):
    """Private, NAS-hosted family photos used only by the memory screen."""

    baby = models.ForeignKey("core.Child", on_delete=models.CASCADE, related_name="memory_photos")
    image = models.ImageField(upload_to=memory_photo_upload_to)
    captured_at = models.DateTimeField(blank=True, null=True)
    caption = models.CharField(blank=True, max_length=180)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    focal_x = models.PositiveSmallIntegerField(default=50)
    focal_y = models.PositiveSmallIntegerField(default=45)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("sort_order", "-captured_at", "-created_at")
        verbose_name = _("Memory photo")
        verbose_name_plural = _("Memory photos")

    def __str__(self):
        return self.caption or "{} photo #{}".format(self.baby, self.pk or "new")

    @staticmethod
    def _now():
        from django.utils import timezone

        return timezone.now()

    def _convert_heif_to_jpeg(self):
        self.image.seek(0)
        with Image.open(self.image) as source:
            converted = ImageOps.exif_transpose(source).convert("RGB")
            output = BytesIO()
            converted.save(output, format="JPEG", quality=90, optimize=True)
        original_name = os.path.basename(self.image.name)
        stem = original_name.rsplit(".", 1)[0] if "." in original_name else original_name
        self.image = ContentFile(output.getvalue(), name="{}.jpg".format(stem))

    def clean(self):
        super().clean()
        if not self.image:
            return
        if not os.path.isdir(settings.MEDIA_ROOT) or not os.access(settings.MEDIA_ROOT, os.W_OK):
            logger.error("Memory photo upload blocked: MEDIA_ROOT is unavailable or not writable")
            raise ValidationError({"image": _("照片上传失败：媒体存储不可写。")})
        if self.image.size > settings.CONTROL_TOWER_MEMORY_MAX_UPLOAD_BYTES:
            raise ValidationError({"image": _("Image is too large.")})
        try:
            image = Image.open(self.image)
            image_format = image.format
            image.verify()
            if image_format in MEMORY_PHOTO_HEIF_FORMATS:
                self._convert_heif_to_jpeg()
            elif image_format not in MEMORY_PHOTO_WEB_FORMATS:
                raise ValidationError(
                    {"image": _("Use a JPEG, PNG, WebP, HEIC, or HEIF image.")}
                )
        # Pillow raises SyntaxError for malformed PNG chunks as well as the
        # documented image exceptions. Treat every invalid image uniformly so
        # an admin upload never leaks a 500 traceback to the family UI.
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
            raise ValidationError({"image": _("The uploaded file is not a valid image.")}) from exc
        finally:
            self.image.seek(0)
        for value in (self.focal_x, self.focal_y):
            if not 0 <= value <= 100:
                raise ValidationError(_("Focal point must be between 0 and 100."))
