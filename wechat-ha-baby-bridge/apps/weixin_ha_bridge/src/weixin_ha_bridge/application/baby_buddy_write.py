from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Protocol, TypeVar

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from weixin_ha_bridge.adapters.database import IdempotencyKeyRow
from weixin_ha_bridge.domain.baby_buddy import (
    BabyBuddyWriteClient,
    ConfirmationRequired,
    DiaperRecord,
    FeedingRecord,
    SleepEnd,
    SleepStart,
    TemperatureRecord,
)


class IdempotencyStore(Protocol):
    def claim(self, key: str) -> bool: ...


class InMemoryIdempotencyStore:
    def __init__(self) -> None:
        self.keys: set[str] = set()

    def claim(self, key: str) -> bool:
        if key in self.keys:
            return False
        self.keys.add(key)
        return True


class SqlAlchemyIdempotencyStore:
    """Durable idempotency claims shared by retries and process restarts."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self.sessions = sessions

    def claim(self, key: str) -> bool:
        try:
            with self.sessions.begin() as session:
                session.add(IdempotencyKeyRow(request_id=key, operation="baby_buddy_write"))
        except IntegrityError:
            return False
        return True


class WritePolicy:
    def __init__(
        self,
        feeding_min_ml: float = 10,
        feeding_max_ml: float = 500,
        temperature_min_c: float = 35,
        temperature_max_c: float = 41,
    ) -> None:
        self.feeding_min_ml = feeding_min_ml
        self.feeding_max_ml = feeding_max_ml
        self.temperature_min_c = temperature_min_c
        self.temperature_max_c = temperature_max_c

    @staticmethod
    def validate_time(value: datetime) -> None:
        now = datetime.now(UTC)
        if value < now - timedelta(hours=24) or value > now + timedelta(minutes=5):
            raise ConfirmationRequired("time outside configured window requires confirmation")


T = TypeVar("T")


class BabyBuddyWriteService:
    """Bridge-only service; do not import this module from agent-runner."""

    def __init__(
        self, client: BabyBuddyWriteClient, idempotency: IdempotencyStore, policy: WritePolicy
    ) -> None:
        self.client = client
        self.idempotency = idempotency
        self.policy = policy

    def _key(self, key: str) -> str:
        return f"baby_buddy:{key}"

    async def _write(
        self, idempotency_key: str, operation: Callable[[], Awaitable[int]]
    ) -> int | None:
        key = self._key(idempotency_key)
        if not self.idempotency.claim(key):
            return None
        # A timeout after the remote server accepts a request is an *unknown*
        # outcome.  Keep the durable claim rather than risk a second health record.
        # Reconciliation is a deliberate operator workflow, never an automatic retry.
        return await operation()

    async def feeding(self, value: FeedingRecord, *, request_id: str) -> int | None:
        self.policy.validate_time(value.started_at)
        self.policy.validate_time(value.ended_at)
        abnormal = not self.policy.feeding_min_ml <= value.amount_ml <= self.policy.feeding_max_ml
        if abnormal and not value.confirmed:
            raise ConfirmationRequired(
                "feeding amount outside configured range requires confirmation"
            )
        return await self._write(
            value.idempotency_key, lambda: self.client.record_feeding(value, request_id=request_id)
        )

    async def sleep_start(self, value: SleepStart, *, request_id: str) -> int | None:
        self.policy.validate_time(value.started_at)
        return await self._write(
            value.idempotency_key, lambda: self.client.start_sleep(value, request_id=request_id)
        )

    async def sleep_end(self, value: SleepEnd, *, request_id: str) -> int | None:
        return await self._write(
            value.idempotency_key, lambda: self.client.end_sleep(value, request_id=request_id)
        )

    async def diaper(self, value: DiaperRecord, *, request_id: str) -> int | None:
        self.policy.validate_time(value.occurred_at)
        return await self._write(
            value.idempotency_key, lambda: self.client.record_diaper(value, request_id=request_id)
        )

    async def temperature(self, value: TemperatureRecord, *, request_id: str) -> int | None:
        self.policy.validate_time(value.occurred_at)
        abnormal = (
            not self.policy.temperature_min_c
            <= value.temperature_c
            <= self.policy.temperature_max_c
        )
        if abnormal and not value.confirmed:
            raise ConfirmationRequired("temperature outside configured range requires confirmation")
        return await self._write(
            value.idempotency_key,
            lambda: self.client.record_temperature(value, request_id=request_id),
        )
