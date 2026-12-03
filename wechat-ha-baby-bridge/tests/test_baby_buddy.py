import json
from datetime import UTC, datetime

import httpx
import pytest

from weixin_ha_bridge.adapters.baby_buddy import FakeBabyBuddyClient, HttpBabyBuddyClient
from weixin_ha_bridge.application.baby_buddy_write import (
    BabyBuddyWriteService,
    InMemoryIdempotencyStore,
    WritePolicy,
)
from weixin_ha_bridge.domain.baby_buddy import (
    BabyBuddyNotFound,
    BabyBuddyRateLimited,
    BabyBuddySchemaError,
    BabyBuddyUnauthorized,
    BabyBuddyUnavailable,
    BabyBuddyValidationError,
    ConfirmationRequired,
    FeedingRecord,
    SleepEnd,
    SleepStart,
    TemperatureRecord,
)


@pytest.mark.anyio
async def test_timer_workflow_and_idempotency_contract() -> None:
    fake = FakeBabyBuddyClient()
    service = BabyBuddyWriteService(fake, InMemoryIdempotencyStore(), WritePolicy())
    now = datetime.now(UTC)
    timer_id = await service.sleep_start(
        SleepStart(started_at=now, idempotency_key="start-1"), request_id="r1"
    )
    assert timer_id == 1
    assert (
        await service.sleep_end(
            SleepEnd(timer_id=timer_id, idempotency_key="end-1"), request_id="r2"
        )
        == 2
    )
    assert fake.calls[0][0] == "sleep_start"
    assert fake.calls[1][0] == "sleep_end"
    assert (
        await service.sleep_end(
            SleepEnd(timer_id=timer_id, idempotency_key="end-1"), request_id="r2"
        )
        is None
    )


@pytest.mark.anyio
async def test_abnormal_values_require_confirmation() -> None:
    service = BabyBuddyWriteService(
        FakeBabyBuddyClient(), InMemoryIdempotencyStore(), WritePolicy()
    )
    with pytest.raises(ConfirmationRequired):
        await service.feeding(
            FeedingRecord(
                started_at=datetime.now(UTC),
                ended_at=datetime.now(UTC),
                amount_ml=600,
                idempotency_key="f1",
            ),
            request_id="r",
        )


@pytest.mark.anyio
async def test_unknown_transport_outcome_is_not_automatically_retried() -> None:
    class FailingClient(FakeBabyBuddyClient):
        async def record_feeding(self, value: FeedingRecord, *, request_id: str) -> int:
            self.calls.append(("feeding", value.model_dump()))
            raise BabyBuddyUnavailable("timeout after request submission")

    client = FailingClient()
    service = BabyBuddyWriteService(client, InMemoryIdempotencyStore(), WritePolicy())
    value = FeedingRecord(
        started_at=datetime.now(UTC),
        ended_at=datetime.now(UTC),
        amount_ml=120,
        idempotency_key="unknown-outcome",
    )
    with pytest.raises(BabyBuddyUnavailable):
        await service.feeding(value, request_id="r1")
    assert await service.feeding(value, request_id="r1") is None
    assert len(client.calls) == 1
    with pytest.raises(ConfirmationRequired):
        await service.temperature(
            TemperatureRecord(
                occurred_at=datetime.now(UTC), temperature_c=34, idempotency_key="t1"
            ),
            request_id="r",
        )


@pytest.mark.anyio
async def test_http_adapter_contract_and_error_mapping() -> None:
    client = HttpBabyBuddyClient("https://example.invalid", "secret", 7, 1)
    await client._client.aclose()
    client._client = httpx.AsyncClient(
        base_url="https://example.invalid/",
        transport=httpx.MockTransport(lambda request: httpx.Response(201, json={"id": 42})),
    )
    result = await client.start_sleep(
        SleepStart(started_at=datetime.now(UTC), idempotency_key="s"), request_id="r"
    )
    assert result == 42
    await client._client.aclose()


@pytest.mark.anyio
async def test_http_adapter_uses_explicit_ml_contract() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json={"id": 42})
        return httpx.Response(
            200,
            json={
                "results": [
                    {"amount": 150, "amount_unit": "ml"},
                    {"amount": 120},
                ]
            },
        )

    client = HttpBabyBuddyClient("https://example.invalid", "secret", 7, 1)
    await client._client.aclose()
    client._client = httpx.AsyncClient(
        base_url="https://example.invalid/", transport=httpx.MockTransport(handler)
    )
    summary = await client.today_feedings(request_id="read-ml")
    assert summary.total_amount_ml == 270
    await client.record_feeding(
        FeedingRecord(
            started_at=datetime.now(UTC),
            ended_at=datetime.now(UTC),
            amount_ml=150,
            idempotency_key="write-ml",
        ),
        request_id="write-ml",
    )
    assert json.loads(requests[-1].content)["amount_unit"] == "ml"
    await client._client.aclose()


@pytest.mark.anyio
async def test_http_adapter_rejects_non_ml_feeding_amounts() -> None:
    client = HttpBabyBuddyClient("https://example.invalid", "secret", 7, 1)
    await client._client.aclose()
    client._client = httpx.AsyncClient(
        base_url="https://example.invalid/",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"results": [{"amount": 5, "amount_unit": "oz"}]}
            )
        ),
    )
    with pytest.raises(BabyBuddySchemaError, match="unsupported feeding amount unit"):
        await client.today_feedings(request_id="read-oz")
    await client._client.aclose()


@pytest.mark.anyio
async def test_http_adapter_propagates_request_id_header() -> None:
    client = HttpBabyBuddyClient("https://example.invalid", "secret", 7, 1)
    await client._client.aclose()
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("X-Request-ID"))
        return httpx.Response(200, json={"results": []})

    client._client = httpx.AsyncClient(
        base_url="https://example.invalid/", transport=httpx.MockTransport(handler)
    )
    await client.today_sleep(request_id="trace-123")
    assert seen == ["trace-123"]
    await client._client.aclose()


@pytest.mark.anyio
async def test_http_adapter_maps_auth_and_schema_errors() -> None:
    client = HttpBabyBuddyClient("https://example.invalid", "secret", 7, 1)
    await client._client.aclose()
    client._client = httpx.AsyncClient(
        base_url="https://example.invalid/",
        transport=httpx.MockTransport(lambda request: httpx.Response(403)),
    )
    with pytest.raises(BabyBuddyUnauthorized):
        await client.today_sleep(request_id="r")
    await client._client.aclose()
    client._client = httpx.AsyncClient(
        base_url="https://example.invalid/",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"wrong": []})),
    )
    with pytest.raises(BabyBuddySchemaError):
        await client.today_sleep(request_id="r")
    await client._client.aclose()


@pytest.mark.anyio
async def test_http_adapter_maps_timeout_error() -> None:
    client = HttpBabyBuddyClient("https://example.invalid", "secret", 7, 1)
    await client._client.aclose()
    client._client = httpx.AsyncClient(
        base_url="https://example.invalid/",
        transport=httpx.MockTransport(
            lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("timeout"))
        ),
    )
    with pytest.raises(BabyBuddyUnavailable, match="timed out"):
        await client.today_sleep(request_id="r")
    await client._client.aclose()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "error"),
    [
        (400, BabyBuddyValidationError),
        (404, BabyBuddyNotFound),
        (429, BabyBuddyRateLimited),
        (500, BabyBuddyUnavailable),
    ],
)
async def test_http_adapter_maps_remaining_http_errors(status: int, error: type[Exception]) -> None:
    client = HttpBabyBuddyClient("https://example.invalid", "secret", 7, 1)
    await client._client.aclose()
    client._client = httpx.AsyncClient(
        base_url="https://example.invalid/",
        transport=httpx.MockTransport(lambda request: httpx.Response(status)),
    )
    with pytest.raises(error):
        await client.today_sleep(request_id="r")
    await client._client.aclose()
