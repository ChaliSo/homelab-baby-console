from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BabyBuddyError(Exception):
    pass


class BabyBuddyUnauthorized(BabyBuddyError):
    pass


class BabyBuddyNotFound(BabyBuddyError):
    pass


class BabyBuddyRateLimited(BabyBuddyError):
    pass


class BabyBuddyValidationError(BabyBuddyError):
    pass


class BabyBuddyUnavailable(BabyBuddyError):
    pass


class BabyBuddySchemaError(BabyBuddyError):
    pass


class ConfirmationRequired(BabyBuddyError):
    pass


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class FeedingRecord(StrictModel):
    started_at: datetime
    ended_at: datetime
    amount_ml: float = Field(gt=0, le=2000)
    feeding_type: str = "formula"
    method: str = "bottle"
    idempotency_key: str = Field(min_length=1, max_length=128)
    confirmed: bool = False

    @field_validator("started_at", "ended_at")
    @classmethod
    def requires_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value


class SleepStart(StrictModel):
    started_at: datetime
    idempotency_key: str = Field(min_length=1, max_length=128)

    @field_validator("started_at")
    @classmethod
    def requires_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value


class SleepEnd(StrictModel):
    timer_id: int = Field(gt=0)
    idempotency_key: str = Field(min_length=1, max_length=128)


class DiaperRecord(StrictModel):
    occurred_at: datetime
    wet: bool
    solid: bool
    idempotency_key: str = Field(min_length=1, max_length=128)

    @field_validator("occurred_at")
    @classmethod
    def requires_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value


class TemperatureRecord(StrictModel):
    occurred_at: datetime
    temperature_c: float = Field(ge=25, le=45)
    idempotency_key: str = Field(min_length=1, max_length=128)
    confirmed: bool = False

    @field_validator("occurred_at")
    @classmethod
    def requires_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value


class Summary(StrictModel):
    count: int = Field(ge=0)
    total_amount_ml: float | None = None
    total_duration_seconds: int | None = None


class Activity(StrictModel):
    timer_id: int
    name: str | None
    started_at: datetime


class BabyBuddyReadClient(Protocol):
    async def today_feedings(self, *, request_id: str) -> Summary: ...
    async def today_sleep(self, *, request_id: str) -> Summary: ...
    async def today_diapers(self, *, request_id: str) -> Summary: ...
    async def latest_feeding(self, *, request_id: str) -> dict[str, object] | None: ...
    async def latest_sleep(self, *, request_id: str) -> dict[str, object] | None: ...
    async def current_activity(self, *, request_id: str) -> Activity | None: ...
    async def recent_records(
        self, kind: str, *, request_id: str, limit: int = 100
    ) -> list[dict[str, object]]: ...


class BabyBuddyWriteClient(Protocol):
    async def record_feeding(self, value: FeedingRecord, *, request_id: str) -> int: ...
    async def start_sleep(self, value: SleepStart, *, request_id: str) -> int: ...
    async def end_sleep(self, value: SleepEnd, *, request_id: str) -> int: ...
    async def record_diaper(self, value: DiaperRecord, *, request_id: str) -> int: ...
    async def record_temperature(self, value: TemperatureRecord, *, request_id: str) -> int: ...


class BabyBuddyClient(BabyBuddyReadClient, BabyBuddyWriteClient, Protocol):
    """The only external Baby Buddy contract; agent-runner receives neither client."""
