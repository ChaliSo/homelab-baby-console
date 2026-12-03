from control_tower.models import MemoryPhoto


def active_memory_photos(child):
    return MemoryPhoto.objects.filter(baby=child, is_active=True).order_by("sort_order", "-captured_at", "-created_at")
