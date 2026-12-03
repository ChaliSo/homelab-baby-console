import logging

from django.conf import settings
from django.db import transaction
from django.core.exceptions import ValidationError
from django.utils import timezone

from core.models import Sleep, Timer

logger = logging.getLogger(__name__)
SLEEP_TIMER_NAMES = ("Sleep", "睡眠")


def stale_after():
    return timezone.timedelta(hours=settings.CONTROL_TOWER_SLEEP_STALE_HOURS)


def get_active_sleep(child, now=None, lock=False):
    now = now or timezone.now()
    queryset = Timer.objects.filter(child=child, active=True, name__in=SLEEP_TIMER_NAMES).order_by("-start")
    if lock:
        queryset = queryset.select_for_update()
    timer = queryset.first()
    if timer and now - timer.start > stale_after():
        return None
    return timer


@transaction.atomic
def start_sleep(child, user, source="dashboard", started_at=None):
    now = started_at or timezone.now()
    timer = get_active_sleep(child, now=now, lock=True)
    if timer:
        return timer, False
    # Preserve stale timers for administrator review but remove them from the
    # active set before starting a new session.
    Timer.objects.filter(child=child, active=True, name__in=SLEEP_TIMER_NAMES, start__lt=now - stale_after()).update(active=False)
    timer = Timer.objects.create(child=child, user=user, name="睡眠", start=now)
    logger.info("control_tower.sleep.started child=%s source=%s", child.pk, source)
    return timer, True


@transaction.atomic
def stop_sleep(child, source="dashboard", ended_at=None):
    ended_at = ended_at or timezone.now()
    timer = get_active_sleep(child, now=ended_at, lock=True)
    if not timer:
        return None, False
    sleep = Sleep.objects.create(child=child, start=timer.start, end=ended_at)
    timer.stop()
    logger.info("control_tower.sleep.stopped child=%s source=%s", child.pk, source)
    return sleep, True


@transaction.atomic
def update_sleep_start(child, started_at):
    """Correct an active timer without interrupting the current sleep."""
    now = timezone.now()
    timer = get_active_sleep(child, now=now, lock=True)
    if not timer:
        return None, False
    if started_at > now:
        raise ValidationError("开始时间不能晚于现在。")
    if now - started_at > stale_after():
        raise ValidationError("开始时间不能早于 16 小时前。")
    timer.start = started_at
    timer.save(update_fields=["start"])
    logger.info("control_tower.sleep.start_updated child=%s", child.pk)
    return timer, True


def close_stale_sleep_timers(queryset=None):
    queryset = queryset or Timer.objects.filter(active=True, name__in=SLEEP_TIMER_NAMES)
    cutoff = timezone.now() - stale_after()
    return queryset.filter(start__lt=cutoff).update(active=False)
