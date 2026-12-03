from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from weixin_ha_bridge.domain.baby_buddy import (
    Activity,
    BabyBuddyClient,
    BabyBuddyNotFound,
    BabyBuddyRateLimited,
    BabyBuddySchemaError,
    BabyBuddyUnauthorized,
    BabyBuddyUnavailable,
    BabyBuddyValidationError,
    DiaperRecord,
    FeedingRecord,
    SleepEnd,
    SleepStart,
    Summary,
    TemperatureRecord,
)


class HttpBabyBuddyClient(BabyBuddyClient):
    """Bridge-only HTTP adapter. Its token is never exposed beyond this object."""

    FEEDING_AMOUNT_UNIT = "ml"

    def __init__(
        self,
        base_url: str,
        token: str,
        child_id: int,
        timeout_seconds: float,
        timezone: str = "Asia/Shanghai",
    ) -> None:
        self.child_id = child_id
        self.timezone = ZoneInfo(timezone)
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": f"Token {token}"},
            timeout=timeout_seconds,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(
        self, method: str, path: str, *, request_id: str, **kwargs: Any
    ) -> dict[str, Any]:
        try:
            response = await self._client.request(
                method, path.lstrip("/"), headers={"X-Request-ID": request_id}, **kwargs
            )
        except httpx.TimeoutException as exc:
            raise BabyBuddyUnavailable("Baby Buddy request timed out") from exc
        except httpx.RequestError as exc:
            raise BabyBuddyUnavailable("Baby Buddy network error") from exc
        if response.status_code in {401, 403}:
            raise BabyBuddyUnauthorized("Baby Buddy authorization failed")
        if response.status_code == 404:
            raise BabyBuddyNotFound("Baby Buddy resource was not found")
        if response.status_code == 429:
            raise BabyBuddyRateLimited("Baby Buddy rate limit exceeded")
        if response.status_code >= 500:
            raise BabyBuddyUnavailable("Baby Buddy server error")
        if response.status_code >= 400:
            raise BabyBuddyValidationError("Baby Buddy rejected the request")
        try:
            data = response.json()
        except ValueError as exc:
            raise BabyBuddySchemaError("Baby Buddy returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise BabyBuddySchemaError("Baby Buddy response schema changed")
        return data

    @staticmethod
    def _time(value: str) -> datetime:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (TypeError, ValueError) as exc:
            raise BabyBuddySchemaError("Baby Buddy response contains an invalid time") from exc

    async def _list(
        self, path: str, *, request_id: str, **params: str | int
    ) -> list[dict[str, Any]]:
        data = await self._request("GET", path, request_id=request_id, params=params)
        results = data.get("results")
        if not isinstance(results, list) or not all(isinstance(item, dict) for item in results):
            raise BabyBuddySchemaError("Baby Buddy list response schema changed")
        return results

    def _today(self) -> tuple[str, str]:
        now = datetime.now(self.timezone)
        return (datetime.combine(now.date(), time.min, self.timezone).isoformat(), now.isoformat())

    @classmethod
    def _amount_ml(cls, row: dict[str, Any]) -> float:
        unit = row.get("amount_unit")
        if unit not in (None, cls.FEEDING_AMOUNT_UNIT):
            raise BabyBuddySchemaError(
                f"Baby Buddy returned unsupported feeding amount unit: {unit}"
            )
        try:
            return float(row.get("amount") or 0)
        except (TypeError, ValueError) as exc:
            raise BabyBuddySchemaError(
                "Baby Buddy response contains an invalid feeding amount"
            ) from exc

    async def today_feedings(self, *, request_id: str) -> Summary:
        start, end = self._today()
        rows = await self._list(
            "/api/feedings/",
            request_id=request_id,
            child=self.child_id,
            start_min=start,
            start_max=end,
        )
        return Summary(count=len(rows), total_amount_ml=sum(self._amount_ml(row) for row in rows))

    async def today_sleep(self, *, request_id: str) -> Summary:
        start, end = self._today()
        rows = await self._list(
            "/api/sleep/",
            request_id=request_id,
            child=self.child_id,
            start_min=start,
            start_max=end,
        )
        total_seconds = sum(self._duration_seconds(row.get("duration")) for row in rows)
        return Summary(count=len(rows), total_duration_seconds=total_seconds)

    @staticmethod
    def _duration_seconds(value: object) -> int:
        if not isinstance(value, str):
            return 0
        try:
            days_part, clock = value.split(" ", 1) if " " in value else ("0", value)
            hours, minutes, seconds = (float(part) for part in clock.split(":"))
            return round(float(days_part) * 86400 + hours * 3600 + minutes * 60 + seconds)
        except (TypeError, ValueError):
            return 0

    async def today_diapers(self, *, request_id: str) -> Summary:
        start, end = self._today()
        rows = await self._list(
            "/api/changes/",
            request_id=request_id,
            child=self.child_id,
            date_min=start,
            date_max=end,
        )
        return Summary(count=len(rows))

    async def latest_feeding(self, *, request_id: str) -> dict[str, object] | None:
        rows = await self._list(
            "/api/feedings/", request_id=request_id, child=self.child_id, limit=1, ordering="-end"
        )
        if rows and rows[0].get("amount") is not None:
            self._amount_ml(rows[0])
        return rows[0] if rows else None

    async def latest_sleep(self, *, request_id: str) -> dict[str, object] | None:
        rows = await self._list(
            "/api/sleep/", request_id=request_id, child=self.child_id, limit=1, ordering="-end"
        )
        return rows[0] if rows else None

    async def current_activity(self, *, request_id: str) -> Activity | None:
        rows = await self._list(
            "/api/timers/", request_id=request_id, child=self.child_id, limit=1, ordering="-start"
        )
        if not rows:
            return None
        row = rows[0]
        if not isinstance(row.get("id"), int) or not isinstance(row.get("start"), str):
            raise BabyBuddySchemaError("Baby Buddy timer response schema changed")
        name = row.get("name")
        return Activity(
            timer_id=row["id"],
            name=name if isinstance(name, str) else None,
            started_at=self._time(row["start"]),
        )

    async def recent_records(
        self, kind: str, *, request_id: str, limit: int = 100
    ) -> list[dict[str, object]]:
        paths = {
            "feeding": "/api/feedings/",
            "diaper": "/api/changes/",
            "sleep": "/api/sleep/",
            "temperature": "/api/temperature/",
        }
        try:
            path = paths[kind]
        except KeyError as exc:
            raise ValueError("unsupported Baby Buddy record kind") from exc
        rows = await self._list(
            path,
            request_id=request_id,
            child=self.child_id,
            limit=limit,
        )
        for row in rows:
            if not isinstance(row.get("id"), int):
                raise BabyBuddySchemaError("Baby Buddy record response schema changed")
        return rows

    async def _create(self, path: str, payload: dict[str, object], *, request_id: str) -> int:
        data = await self._request("POST", path, request_id=request_id, json=payload)
        item_id = data.get("id")
        if not isinstance(item_id, int):
            raise BabyBuddySchemaError("Baby Buddy create response schema changed")
        return item_id

    async def record_feeding(self, value: FeedingRecord, *, request_id: str) -> int:
        return await self._create(
            "/api/feedings/",
            {
                "child": self.child_id,
                "start": value.started_at.isoformat(),
                "end": value.ended_at.isoformat(),
                "amount": value.amount_ml,
                "amount_unit": self.FEEDING_AMOUNT_UNIT,
                "type": value.feeding_type,
                "method": value.method,
            },
            request_id=request_id,
        )

    async def start_sleep(self, value: SleepStart, *, request_id: str) -> int:
        return await self._create(
            "/api/timers/",
            {"child": self.child_id, "name": "sleep", "start": value.started_at.isoformat()},
            request_id=request_id,
        )

    async def end_sleep(self, value: SleepEnd, *, request_id: str) -> int:
        return await self._create("/api/sleep/", {"timer": value.timer_id}, request_id=request_id)

    async def record_diaper(self, value: DiaperRecord, *, request_id: str) -> int:
        return await self._create(
            "/api/changes/",
            {
                "child": self.child_id,
                "time": value.occurred_at.isoformat(),
                "wet": value.wet,
                "solid": value.solid,
            },
            request_id=request_id,
        )

    async def record_temperature(self, value: TemperatureRecord, *, request_id: str) -> int:
        return await self._create(
            "/api/temperature/",
            {
                "child": self.child_id,
                "time": value.occurred_at.isoformat(),
                "temperature": value.temperature_c,
            },
            request_id=request_id,
        )


class FakeBabyBuddyClient(BabyBuddyClient):
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []
        self._next_id = 1
        self.activity: Activity | None = None
        self.records: dict[str, list[dict[str, object]]] = {
            "feeding": [],
            "diaper": [],
            "sleep": [],
            "temperature": [],
        }

    async def _write(self, name: str, payload: dict[str, object]) -> int:
        self.calls.append((name, payload))
        item_id = self._next_id
        self._next_id += 1
        return item_id

    async def today_feedings(self, *, request_id: str) -> Summary:
        return Summary(count=0, total_amount_ml=0)

    async def today_sleep(self, *, request_id: str) -> Summary:
        return Summary(count=0)

    async def today_diapers(self, *, request_id: str) -> Summary:
        return Summary(count=0)

    async def latest_feeding(self, *, request_id: str) -> dict[str, object] | None:
        return None

    async def latest_sleep(self, *, request_id: str) -> dict[str, object] | None:
        return None

    async def current_activity(self, *, request_id: str) -> Activity | None:
        return self.activity

    async def recent_records(
        self, kind: str, *, request_id: str, limit: int = 100
    ) -> list[dict[str, object]]:
        del request_id
        return self.records[kind][:limit]

    async def record_feeding(self, value: FeedingRecord, *, request_id: str) -> int:
        return await self._write("feeding", value.model_dump())

    async def start_sleep(self, value: SleepStart, *, request_id: str) -> int:
        return await self._write("sleep_start", value.model_dump())

    async def end_sleep(self, value: SleepEnd, *, request_id: str) -> int:
        return await self._write("sleep_end", value.model_dump())

    async def record_diaper(self, value: DiaperRecord, *, request_id: str) -> int:
        return await self._write("diaper", value.model_dump())

    async def record_temperature(self, value: TemperatureRecord, *, request_id: str) -> int:
        return await self._write("temperature", value.model_dump())
