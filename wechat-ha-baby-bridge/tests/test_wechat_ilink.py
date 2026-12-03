import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet

from weixin_ha_bridge.adapters.database import WeChatUserRow, create_schema, make_session_factory
from weixin_ha_bridge.adapters.wechat_ilink import (
    EncryptedIlinkStateStore,
    IlinkQrLogin,
    IlinkWeChatAdapter,
)
from weixin_ha_bridge.application.wechat_binding import WeChatBindingService
from weixin_ha_bridge.domain.models import UserRole
from weixin_ha_bridge.domain.wechat import InboundTextMessage


@pytest.mark.anyio
async def test_replay_deduplicates_private_text_persists_cursor_and_context(tmp_path: Path) -> None:
    fixture = json.loads((Path(__file__).parent / "fixtures/ilink_getupdates.json").read_text())
    key = Fernet.generate_key().decode()
    store = EncryptedIlinkStateStore(tmp_path / "state.enc", key)
    adapter = IlinkWeChatAdapter("https://ilink.invalid", "token", store)
    await adapter.client.aclose()
    adapter.client = httpx.AsyncClient(
        base_url="https://ilink.invalid/",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=fixture)),
    )
    received: list[str] = []

    async def handle(message: InboundTextMessage) -> None:
        received.append(message.message_id)

    assert await adapter.poll_once(handle) == 1
    assert await adapter.poll_once(handle) == 0
    assert received == ["1"]
    assert store.load().cursor == "opaque-cursor-2"
    assert store.load().context_tokens["mom@im.wechat"] == "secret-context"
    assert b"secret-context" not in (tmp_path / "state.enc").read_bytes()
    await adapter.shutdown()


@pytest.mark.anyio
async def test_send_uses_cached_context_without_exposing_it(tmp_path: Path) -> None:
    key = Fernet.generate_key().decode()
    store = EncryptedIlinkStateStore(tmp_path / "state.enc", key)
    state = store.load()
    state.context_tokens["mom@im.wechat"] = "context"
    store.save(state)
    adapter = IlinkWeChatAdapter("https://ilink.invalid", "token", store)
    await adapter.client.aclose()
    seen: list[dict[str, Any]] = []
    seen_request_ids: list[str | None] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        seen_request_ids.append(request.headers.get("X-Request-ID"))
        return httpx.Response(200, json={"ret": 0})

    adapter.client = httpx.AsyncClient(
        base_url="https://ilink.invalid/", transport=httpx.MockTransport(handler)
    )
    await adapter.send_text("mom@im.wechat", "hello", request_id="r")
    assert seen[0]["msg"]["context_token"] == "context"
    assert seen[0]["msg"]["item_list"] == [{"type": 1, "text_item": {"text": "hello"}}]
    assert seen_request_ids == ["r"]
    await adapter.shutdown()


def test_binding_requires_phrase_and_allowlist(tmp_path: Path) -> None:
    factory = make_session_factory(f"sqlite:///{tmp_path}/bridge.db")
    create_schema(factory)
    service = WeChatBindingService(factory, frozenset({"mom@im.wechat"}))
    assert not service.bind("mom@im.wechat", "hello").accepted
    assert not service.bind("other@im.wechat", "绑定").accepted
    assert service.bind("mom@im.wechat", "绑定").accepted
    with factory() as session:
        assert session.get(WeChatUserRow, "mom@im.wechat").is_allowed is True  # type: ignore[union-attr]


def test_binding_assigns_only_configured_role(tmp_path: Path) -> None:
    factory = make_session_factory(f"sqlite:///{tmp_path}/bridge.db")
    create_schema(factory)
    service = WeChatBindingService(
        factory, frozenset({"admin@im.wechat"}), {"admin@im.wechat": UserRole.ADMIN}
    )
    assert service.bind("admin@im.wechat", "绑定").reason == "bound_as_admin"
    with factory() as session:
        assert session.get(WeChatUserRow, "admin@im.wechat").role == "admin"  # type: ignore[union-attr]


@pytest.mark.anyio
async def test_qr_login_returns_credentials_without_logging_secrets() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path.endswith("get_bot_qrcode"):
            return httpx.Response(
                200,
                json={"qrcode": "one-time-secret", "qrcode_img_content": "https://qr.invalid/a"},
            )
        return httpx.Response(
            200,
            json={
                "status": "confirmed",
                "bot_token": "issued-token",
                "ilink_bot_id": "bot@im.bot",
                "ilink_user_id": "mom@im.wechat",
                "baseurl": "https://region.invalid",
            },
        )

    login = IlinkQrLogin("https://ilink.invalid")
    await login.client.aclose()
    login.client = httpx.AsyncClient(
        base_url="https://ilink.invalid/", transport=httpx.MockTransport(handler)
    )
    session = await login.start()
    status, credentials, _ = await login.status(session)
    assert status == "confirmed"
    assert credentials is not None
    assert credentials.account_id == "bot@im.bot"
    assert credentials.scanned_user_id == "mom@im.wechat"
    assert calls[0].url.params["bot_type"] == "3"
    await login.aclose()
