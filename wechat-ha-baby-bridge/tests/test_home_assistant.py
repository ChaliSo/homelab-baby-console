from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from weixin_ha_bridge.adapters.database import create_schema
from weixin_ha_bridge.adapters.home_assistant import HttpHomeAssistantReadClient
from weixin_ha_bridge.config import Settings
from weixin_ha_bridge.main import create_app


@pytest.mark.anyio
async def test_read_adapter_allows_only_configured_entity_and_parses_state() -> None:
    client = HttpHomeAssistantReadClient(
        "https://ha.invalid", "secret", frozenset({"sensor.baby_room"}), 1
    )
    await client._client.aclose()
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("X-Request-ID"))
        return httpx.Response(
            200, json={"entity_id": "sensor.baby_room", "state": "22.1", "attributes": {}}
        )

    client._client = httpx.AsyncClient(
        base_url="https://ha.invalid/",
        transport=httpx.MockTransport(handler),
    )
    assert await client.state_of("sensor.baby_room", request_id="r") == "22.1"
    assert seen == ["r"]
    with pytest.raises(Exception, match="allowlisted"):
        await client.state_of("switch.not_allowed", request_id="r")
    await client._client.aclose()


@pytest.mark.anyio
async def test_ha_webhook_requires_independent_secret(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path}/ha.db",
            ha_webhook_token=SecretStr("webhook-secret"),
        )
    )
    create_schema(app.state.notification_service.sessions)
    body = {
        "event": "diaper_logged",
        "request_id": "ha-1",
        "data": {"wet": "true", "solid": "false"},
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.post("/api/ha/events", json=body)).status_code == 401
        response = await client.post(
            "/api/ha/events", json=body, headers={"X-Bridge-Webhook-Token": "webhook-secret"}
        )
    assert response.status_code == 200
    assert response.json()["request_id"] == "ha-1"
