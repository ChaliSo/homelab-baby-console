import asyncio
import json
import logging
import os
from pathlib import Path

from weixin_ha_bridge.application.notifications import NotificationService
from weixin_ha_bridge.domain.baby_buddy import BabyBuddyReadClient
from weixin_ha_bridge.domain.models import AuthenticatedUser, UserRole

logger = logging.getLogger(__name__)


class RecordCursorStore:
    """Persist non-secret per-resource high-water marks atomically."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> dict[str, int]:
        if not self.path.exists():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError("Baby Buddy notification state cannot be read") from exc
        if not isinstance(payload, dict) or any(
            not isinstance(key, str) or not isinstance(value, int) or value < 0
            for key, value in payload.items()
        ):
            raise ValueError("Baby Buddy notification state is invalid")
        return payload

    def save(self, cursors: dict[str, int]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(cursors, sort_keys=True), encoding="utf-8")
        os.chmod(temporary, 0o600)
        temporary.replace(self.path)
        os.chmod(self.path, 0o600)


class BabyBuddyNotificationPoller:
    KINDS = ("feeding", "diaper", "sleep", "temperature")

    def __init__(
        self,
        reader: BabyBuddyReadClient,
        notifications: NotificationService,
        recipient: str,
        store: RecordCursorStore,
        poll_seconds: float,
    ) -> None:
        self.reader = reader
        self.notifications = notifications
        self.recipient = recipient
        self.store = store
        self.poll_seconds = max(poll_seconds, 1.0)
        self.stop_event = asyncio.Event()
        self.cursors = store.load()

    @staticmethod
    def _data(kind: str, row: dict[str, object]) -> tuple[str, dict[str, str]]:
        if kind == "feeding":
            return "record_feeding", {
                "amount": str(row.get("amount", "未知")),
                "time": str(row.get("end") or row.get("start") or "时间未知"),
            }
        if kind == "diaper":
            wet, solid = row.get("wet") is True, row.get("solid") is True
            if wet and solid:
                detail = "尿湿+便便"
            elif wet:
                detail = "尿湿"
            elif solid:
                detail = "便便"
            else:
                detail = "其他"
            return "record_diaper", {
                "detail": detail,
                "time": str(row.get("time", "时间未知")),
            }
        if kind == "sleep":
            duration = row.get("duration")
            minutes = (
                round(_duration_seconds(duration) / 60) if isinstance(duration, str) else "未知"
            )
            return "record_sleep", {
                "duration": str(minutes),
                "time": str(row.get("end") or row.get("start") or "时间未知"),
            }
        return "record_temperature", {
            "temperature": str(row.get("temperature", "未知")),
            "time": str(row.get("time", "时间未知")),
        }

    async def poll_once(self) -> int:
        delivered = 0
        actor = AuthenticatedUser(self.recipient, UserRole.ADMIN)
        for kind in self.KINDS:
            rows = await self.reader.recent_records(
                kind, request_id=f"baby-buddy-poll:{kind}", limit=100
            )
            valid = [row for row in rows if isinstance(row.get("id"), int)]
            valid.sort(key=_record_id)
            if kind not in self.cursors:
                self.cursors[kind] = max((_record_id(row) for row in valid), default=0)
                self.store.save(self.cursors)
                continue
            for row in valid:
                item_id = _record_id(row)
                if item_id <= self.cursors[kind]:
                    continue
                template, data = self._data(kind, row)
                await self.notifications.notify(
                    actor,
                    self.recipient,
                    template,
                    data,
                    f"baby-buddy-record:{kind}:{item_id}",
                )
                self.cursors[kind] = item_id
                self.store.save(self.cursors)
                delivered += 1
        return delivered

    async def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                await self.poll_once()
            except Exception as exc:
                logger.warning("baby_buddy_notification_poll_failed error=%s", type(exc).__name__)
            try:
                await asyncio.wait_for(self.stop_event.wait(), timeout=self.poll_seconds)
            except TimeoutError:
                pass

    async def shutdown(self) -> None:
        self.stop_event.set()


def _record_id(row: dict[str, object]) -> int:
    value = row["id"]
    assert isinstance(value, int)
    return value


def _duration_seconds(value: object) -> int:
    if not isinstance(value, str):
        return 0
    try:
        days_part, clock = value.split(" ", 1) if " " in value else ("0", value)
        hours, minutes, seconds = (float(part) for part in clock.split(":"))
        return round(float(days_part) * 86400 + hours * 3600 + minutes * 60 + seconds)
    except (TypeError, ValueError):
        return 0
