from pathlib import Path

import httpx
import pytest

from weixin_ha_bridge.adapters.database import create_schema
from weixin_ha_bridge.config import Settings
from weixin_ha_bridge.main import create_app


@pytest.mark.anyio
async def test_fake_channel_ingress_requires_development_token(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path}/bridge.db",
            allowed_message_user_ids=frozenset({"hbl02-caregiver"}),
            fake_channel_ingress_token="local-test-token",  # type: ignore[arg-type]
        )
    )
    create_schema(app.state.sessions)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        body = {
            "message_id": "bind-1",
            "sender_id": "hbl02-caregiver",
            "text": "绑定",
        }
        assert (await client.post("/api/dev/fake-message", json=body)).status_code == 401
        response = await client.post(
            "/api/dev/fake-message",
            json=body,
            headers={"X-Fake-Channel-Token": "local-test-token"},
        )
    assert response.status_code == 200
    assert response.json() == {"message_id": "bind-1", "replies": ["绑定成功。"]}


@pytest.mark.anyio
async def test_fake_channel_ingress_is_disabled_in_production(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            runtime_mode="production",
            message_channel="fake",
            database_url=f"sqlite:///{tmp_path}/bridge.db",
            fake_channel_ingress_token="local-test-token",  # type: ignore[arg-type]
        )
    )
    create_schema(app.state.sessions)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/dev/fake-message",
            json={"message_id": "m1", "sender_id": "u1", "text": "绑定"},
            headers={"X-Fake-Channel-Token": "local-test-token"},
        )
    assert response.status_code == 404
