import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from weixin_ha_bridge.adapters.database import create_schema
from weixin_ha_bridge.adapters.feishu import (
    FeishuAdapter,
    FeishuProtocolError,
    FeishuVerificationError,
)
from weixin_ha_bridge.config import Settings
from weixin_ha_bridge.domain.wechat import InboundTextMessage
from weixin_ha_bridge.main import create_app


def _event(text: str = "今天奶量", *, chat_type: str = "p2p") -> dict[str, Any]:
    return {
        "schema": "2.0",
        "header": {
            "event_id": "event-1",
            "token": "verify-secret",
            "event_type": "im.message.receive_v1",
            "app_id": "cli_test",
        },
        "event": {
            "sender": {"sender_id": {"open_id": "ou_mom"}},
            "message": {
                "chat_type": chat_type,
                "message_type": "text",
                "content": json.dumps({"text": text}),
            },
        },
    }


def test_feishu_verifies_challenge_and_normalizes_private_text() -> None:
    adapter = FeishuAdapter(
        "https://open.feishu.invalid", "cli_test", "app-secret", "verify-secret"
    )
    challenge = adapter.parse_event(
        {"type": "url_verification", "token": "verify-secret", "challenge": "abc"}
    )
    assert challenge.challenge == "abc"
    assert adapter.parse_event(_event()).message == InboundTextMessage(
        "feishu:event-1", "ou_mom", "今天奶量", channel="feishu"
    )
    assert adapter.parse_event(_event(chat_type="group")).message is None
    assert "app-secret" not in repr(adapter)


def test_feishu_rejects_bad_verification_and_encrypted_callbacks() -> None:
    adapter = FeishuAdapter(
        "https://open.feishu.invalid", "cli_test", "app-secret", "verify-secret"
    )
    with pytest.raises(FeishuVerificationError):
        adapter.parse_event({"type": "url_verification", "token": "wrong", "challenge": "abc"})
    with pytest.raises(FeishuProtocolError, match="encrypted"):
        adapter.parse_event({"encrypt": "ciphertext"})


@pytest.mark.anyio
async def test_feishu_send_uses_tenant_token_and_open_id() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if "tenant_access_token" in request.url.path:
            return httpx.Response(
                200, json={"code": 0, "tenant_access_token": "tenant-secret", "expire": 7200}
            )
        return httpx.Response(200, json={"code": 0, "msg": "success"})

    adapter = FeishuAdapter(
        "https://open.feishu.invalid",
        "cli_test",
        "app-secret",
        "verify-secret",
        transport=httpx.MockTransport(handler),
    )
    await adapter.send_text("ou_mom", "绑定成功。", request_id="req-1")
    token_request = json.loads(requests[0].content)
    assert token_request == {"app_id": "cli_test", "app_secret": "app-secret"}
    message_request = json.loads(requests[1].content)
    assert requests[1].url.params["receive_id_type"] == "open_id"
    assert requests[1].headers["authorization"] == "Bearer tenant-secret"
    assert message_request["receive_id"] == "ou_mom"
    assert json.loads(message_request["content"]) == {"text": "绑定成功。"}
    await adapter.aclose()


@pytest.mark.anyio
async def test_feishu_callback_route_reaches_existing_binding_flow(tmp_path: Path) -> None:
    sends: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if "tenant_access_token" in request.url.path:
            return httpx.Response(
                200, json={"code": 0, "tenant_access_token": "tenant-secret", "expire": 7200}
            )
        sends.append(json.loads(request.content))
        return httpx.Response(200, json={"code": 0})

    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/bridge.db",
        message_channel="feishu",
        feishu_app_id="cli_test",
        feishu_app_secret=SecretStr("app-secret"),
        feishu_verification_token=SecretStr("verify-secret"),
        allowed_message_user_ids=frozenset({"ou_mom"}),
        allowed_message_user_roles={"ou_mom": "admin"},
    )
    app = create_app(settings)
    create_schema(app.state.sessions)
    original = app.state.feishu_adapter
    await original.aclose()
    adapter = FeishuAdapter(
        "https://open.feishu.invalid",
        "cli_test",
        "app-secret",
        "verify-secret",
        transport=httpx.MockTransport(handler),
    )
    app.state.feishu_adapter = adapter
    app.state.wechat_adapter = adapter
    app.state.inbound_message_service.adapter = adapter
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/api/channels/feishu/events", json=_event("绑定"))
    assert response.status_code == 200
    assert json.loads(sends[0]["content"]) == {"text": "绑定成功。"}
    await adapter.aclose()
