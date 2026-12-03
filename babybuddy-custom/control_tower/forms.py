import os

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from control_tower.models import MemoryPhoto


class MemoryPhotoAdminForm(forms.ModelForm):
    """Validate NAS media availability before Django tries to save an upload.

    Storage errors otherwise escape from `ImageField.save()` after the admin
    form has validated, which used to surface as an opaque HTTP 500 page.
    """

    class Meta:
        model = MemoryPhoto
        fields = "__all__"

    def clean_image(self):
        image = self.cleaned_data.get("image")
        media_root = str(settings.MEDIA_ROOT)
        if image and (not os.path.isdir(media_root) or not os.access(media_root, os.W_OK)):
            raise ValidationError(
                _("照片上传失败：媒体存储不可写。请检查 NAS 的 MEDIA_ROOT 挂载和权限。")
            )
        return image


class MemoryPhotoForm(forms.ModelForm):
    """Family-facing upload form for photos shown by the control tower."""

    class Meta:
        model = MemoryPhoto
        fields = ["baby", "image", "captured_at", "caption", "sort_order"]
        widgets = {
            "captured_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}
            ),
            "caption": forms.TextInput(attrs={"maxlength": 180, "placeholder": "例如：第一次去公园"}),
            "sort_order": forms.NumberInput(attrs={"min": 0, "max": 999}),
        }

    def __init__(self, *args, children=None, **kwargs):
        super().__init__(*args, **kwargs)
        if children is not None:
            self.fields["baby"].queryset = children
        self.fields["image"].help_text = "支持 JPEG、PNG、WebP、HEIC、HEIF，单张不超过 15 MB。"
        self.fields["captured_at"].required = False
        self.fields["caption"].required = False
        self.fields["sort_order"].required = False
