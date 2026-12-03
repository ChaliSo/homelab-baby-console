import asyncio
import json
from pathlib import Path

import httpx
import pytest

from weixin_ha_bridge.adapters.telegram import (
    TelegramAdapter,
    TelegramOffsetStore,
    TelegramProtocolError,
)
from weixin_ha_bridge.domain.wechat import InboundTextMessage


@pytest.mark.anyio
async def test_telegram_private_text_poll_and_send(tmp_path: Path) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": [
                        {
                            "update_id": 41,
                            "message": {
                                "text": "奶 150ml",
                                "from": {"id": 123, "is_bot": False},
                                "chat": {"id": 123, "type": "private"},
                            },
                        }
                    ],
                },
            )
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 9}})

    store = TelegramOffsetStore(tmp_path / "telegram.json")
    adapter = TelegramAdapter(
        "https://api.telegram.invalid",
        "123456:test-secret-token",
        store,
        poll_timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )
    messages: list[InboundTextMessage] = []

    async def collect(message: InboundTextMessage) -> None:
        messages.append(message)

    assert await adapter.poll_once(collect) == 1
    assert requests[0].url.path == "/bot123456:test-secret-token/getUpdates"
    assert messages == [InboundTextMessage("telegram:41", "123", "奶 150ml", channel="telegram")]
    assert store.load() == 42
    await adapter.send_text("123", "已记录", request_id="req-1")
    sent = json.loads(requests[-1].content)
    assert sent == {"chat_id": 123, "text": "已记录"}
    assert repr(adapter) == "TelegramAdapter(token=[REDACTED])"
    await adapter.shutdown()


@pytest.mark.anyio
async def test_telegram_ignores_groups_and_non_text(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            json={
                "ok": True,
                "result": [
                    {
                        "update_id": 1,
                        "message": {
                            "text": "绑定",
                            "from": {"id": 7},
                            "chat": {"id": -99, "type": "group"},
                        },
                    },
                    {
                        "update_id": 2,
                        "message": {
                            "photo": [],
                            "from": {"id": 7},
                            "chat": {"id": 7, "type": "private"},
                        },
                    },
                ],
            },
        )

    adapter = TelegramAdapter(
        "https://api.telegram.invalid",
        "secret",
        TelegramOffsetStore(tmp_path / "offset.json"),
        poll_timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )
    messages: list[InboundTextMessage] = []

    async def collect(message: InboundTextMessage) -> None:
        messages.append(message)

    assert await adapter.poll_once(collect) == 0
    assert messages == []
    assert adapter._offset == 3
    await adapter.shutdown()


@pytest.mark.anyio
async def test_telegram_error_is_redacted(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(401, json={"ok": False})

    adapter = TelegramAdapter(
        "https://api.telegram.invalid",
        "123456:never-leak-this",
        TelegramOffsetStore(tmp_path / "offset.json"),
        poll_timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(TelegramProtocolError) as raised:
        await adapter.poll_once(lambda message: _unused(message))
    assert "never-leak-this" not in str(raised.value)
    await adapter.shutdown()


@pytest.mark.anyio
async def test_telegram_run_recovers_and_notifies_once(tmp_path: Path, monkeypatch) -> None:
    adapter = TelegramAdapter(
        "https://api.telegram.invalid",
        "secret",
        TelegramOffsetStore(tmp_path / "offset.json"),
        poll_timeout_seconds=1,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True})),
    )
    poll_calls = 0
    notifications: list[str] = []

    async def flaky_poll_once(handler):
        nonlocal poll_calls
        del handler
        poll_calls += 1
        if poll_calls == 1:
            raise TelegramProtocolError("temporary outage")
        adapter.stop_event.set()
        return 0

    async def broken_notification(detail: str) -> None:
        notifications.append(detail)
        raise RuntimeError("notification channel unavailable")

    async def timeout_immediately(awaitable, *, timeout):
        del timeout
        awaitable.close()
        raise TimeoutError

    adapter.poll_once = flaky_poll_once
    monkeypatch.setattr(asyncio, "wait_for", timeout_immediately)

    await adapter.run(_unused, broken_notification)

    assert poll_calls == 2
    assert notifications == ["temporary outage"]
    assert adapter.health.healthy is False
    await adapter.shutdown()


async def _unused(message: InboundTextMessage) -> None:
    del message
