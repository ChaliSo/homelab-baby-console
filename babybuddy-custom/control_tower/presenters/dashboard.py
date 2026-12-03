from django.utils import timezone

from control_tower.services.memory_service import active_memory_photos
from control_tower.services.sleep_service import get_active_sleep


def display_name(child):
    for attribute in ("nickname", "first_name", "given_name", "display_name"):
        value = getattr(child, attribute, "")
        if value and str(value).strip():
            return str(value).strip()
    return str(child)


def control_tower_context(child):
    now = timezone.now()
    active = get_active_sleep(child, now=now)
    photos = list(active_memory_photos(child))
    local_now = timezone.localtime(now)
    hour = local_now.hour
    if 8 <= hour < 10:
        sleep_label, sleep_eyebrow = "晨间小憩", "正在晨间小憩"
    elif 10 <= hour < 16:
        sleep_label, sleep_eyebrow = "午睡中", "正在午睡"
    elif 16 <= hour < 20:
        sleep_label, sleep_eyebrow = "傍晚小憩", "正在傍晚小憩"
    else:
        sleep_label, sleep_eyebrow = "睡眠中", "正在睡觉"
    is_daytime_sleep = 8 <= hour < 20
    return {
        "display_name": display_name(child),
        "sleep": {
            "active": bool(active),
            "started_at": active.start.isoformat() if active else None,
            "started_label": timezone.localtime(active.start).strftime("%H:%M") if active else None,
            "started_input": timezone.localtime(active.start).strftime("%Y-%m-%dT%H:%M") if active else None,
            # Copy follows the family rhythm. Visual theme remains controlled
            # by the user's Auto / Bright / Night preference in the browser.
            "label": sleep_label,
            "eyebrow": sleep_eyebrow,
            "is_daytime": is_daytime_sleep,
        },
        "memory_photos": photos,
    }
