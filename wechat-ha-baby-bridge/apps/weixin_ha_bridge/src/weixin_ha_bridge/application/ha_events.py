"""Fixed HA event translation; HA never receives a generic Bridge command channel."""

from datetime import UTC, datetime

from homelab_common.errors import ApplicationError
from weixin_ha_bridge.application.baby_buddy_write import BabyBuddyWriteService
from weixin_ha_bridge.application.notifications import NotificationService
from weixin_ha_bridge.domain.baby_buddy import DiaperRecord, FeedingRecord, SleepStart
from weixin_ha_bridge.domain.models import AuthenticatedUser, UserRole


class HaEventService:
    def __init__(
        self,
        writer: BabyBuddyWriteService,
        notifications: NotificationService,
        admin_recipient: str | None,
    ) -> None:
        self.writer = writer
        self.notifications = notifications
        self.admin_recipient = admin_recipient

    @staticmethod
    def _bool(data: dict[str, str], field: str) -> bool:
        value = data.get(field, "").lower()
        if value not in {"true", "false"}:
            raise ApplicationError("invalid_ha_event", f"{field} must be true or false", 422)
        return value == "true"

    async def handle(self, event: str, data: dict[str, str], *, request_id: str) -> None:
        now = datetime.now(UTC)
        key = f"ha:{request_id}"
        actor = AuthenticatedUser("home-assistant", UserRole.ADMIN)
        record_type: str | None = None
        result: int | None = None
        try:
            if event == "sleep_started":
                record_type = "sleep_start"
                result = await self.writer.sleep_start(
                    SleepStart(started_at=now, idempotency_key=key), request_id=request_id
                )
                template = "sleep_started"
            elif event == "diaper_logged":
                record_type = "diaper"
                result = await self.writer.diaper(
                    DiaperRecord(
                        occurred_at=now,
                        wet=self._bool(data, "wet"),
                        solid=self._bool(data, "solid"),
                        idempotency_key=key,
                    ),
                    request_id=request_id,
                )
                template = "diaper_logged"
            elif event == "feeding_completed":
                try:
                    amount = float(data["amount_ml"])
                except (KeyError, ValueError) as exc:
                    raise ApplicationError(
                        "invalid_ha_event", "amount_ml must be a number", 422
                    ) from exc
                record_type = "feeding"
                result = await self.writer.feeding(
                    FeedingRecord(
                        started_at=now,
                        ended_at=now,
                        amount_ml=amount,
                        idempotency_key=key,
                    ),
                    request_id=request_id,
                )
                template = "feeding_completed"
            elif event == "write_failed":
                template = "write_failed"
            else:
                raise ApplicationError("invalid_ha_event", "event is not supported", 422)
        except ApplicationError:
            raise
        except Exception as exc:
            if record_type is not None:
                self.notifications.record_write_audit(
                    actor,
                    request_id,
                    record_type,
                    "failed",
                    error=type(exc).__name__,
                )
            # Do not claim success after the Baby Buddy write failed.
            raise ApplicationError(
                "baby_buddy_write_failed", "Baby Buddy write failed", 503
            ) from exc

        if record_type is not None:
            self.notifications.record_write_audit(
                actor,
                request_id,
                record_type,
                "duplicate" if result is None else "succeeded",
            )
        if self.admin_recipient is not None:
            # A duplicate write must still re-attempt a previously pending
            # notification; NotificationService itself suppresses already-sent ones.
            actor = AuthenticatedUser(self.admin_recipient, UserRole.ADMIN)
            await self.notifications.notify(
                actor, self.admin_recipient, template, {}, f"notify:{request_id}"
            )
