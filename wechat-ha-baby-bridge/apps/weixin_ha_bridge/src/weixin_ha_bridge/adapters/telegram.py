import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from weixin_ha_bridge.domain.ports import MessageAdapter
from weixin_ha_bridge.domain.wechat import InboundTextMessage


class TelegramProtocolError(Exception):
    """A redacted Telegram transport or schema failure."""


@dataclass(slots=True)
class TelegramHealth:
    healthy: bool = False
    last_error: str | None = None


class TelegramOffsetStore:
    """Persist only the non-secret getUpdates offset with owner-only permissions."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> int:
        if not self.path.exists():
            return 0
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            offset = payload["offset"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise TelegramProtocolError("Telegram offset state cannot be read") from exc
        if not isinstance(offset, int) or offset < 0:
            raise TelegramProtocolError("Telegram offset state is invalid")
        return offset

    def save(self, offset: int) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps({"offset": offset}), encoding="utf-8")
        os.chmod(temporary, 0o600)
        temporary.replace(self.path)
        os.chmod(self.path, 0o600)


class TelegramAdapter(MessageAdapter):
    """Telegram Bot API adapter restricted to text messages in private chats."""

    def __init__(
        self,
        api_base_url: str,
        bot_token: str,
        state_store: TelegramOffsetStore,
        request_timeout_seconds: float = 10.0,
        poll_timeout_seconds: float = 35.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not bot_token:
            raise TelegramProtocolError("Telegram bot token is missing")
        self._offset_store = state_store
        self._offset = state_store.load()
        self._poll_timeout = poll_timeout_seconds
        self.health = TelegramHealth()
        self.stop_event = asyncio.Event()
        self._unhealthy_notified = False
        self.client = httpx.AsyncClient(
            # Keep the token after an absolute-path slash. A relative URL beginning
            # with ``bot<id>:<secret>`` is parsed by HTTP clients as a URI scheme.
            base_url=api_base_url.rstrip("/") + f"/bot{bot_token}/",
            timeout=httpx.Timeout(max(request_timeout_seconds, poll_timeout_seconds + 5)),
            transport=transport,
        )

    def __repr__(self) -> str:
        return "TelegramAdapter(token=[REDACTED])"

    async def _call(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = await self.client.post(method, json=payload)
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TelegramProtocolError("Telegram transport or response error") from exc
        if not isinstance(body, dict):
            raise TelegramProtocolError("Telegram response schema changed")
        if body.get("ok") is not True:
            raise TelegramProtocolError("Telegram rejected the request")
        return body

    @staticmethod
    def _parse_update(update: dict[str, Any]) -> InboundTextMessage | None:
        update_id = update.get("update_id")
        message = update.get("message")
        if not isinstance(update_id, int) or not isinstance(message, dict):
            return None
        chat = message.get("chat")
        sender = message.get("from")
        text = message.get("text")
        if (
            not isinstance(chat, dict)
            or chat.get("type") != "private"
            or not isinstance(sender, dict)
            or sender.get("is_bot") is True
            or not isinstance(text, str)
            or not text
        ):
            return None
        sender_id = sender.get("id")
        chat_id = chat.get("id")
        if not isinstance(sender_id, int) or sender_id != chat_id:
            return None
        return InboundTextMessage(
            message_id=f"telegram:{update_id}",
            sender_id=str(sender_id),
            text=text,
            channel="telegram",
        )

    async def poll_once(self, handler: Callable[[InboundTextMessage], Awaitable[None]]) -> int:
        body = await self._call(
            "getUpdates",
            {
                "offset": self._offset,
                "timeout": int(self._poll_timeout),
                "allowed_updates": ["message"],
            },
        )
        updates = body.get("result")
        if not isinstance(updates, list):
            raise TelegramProtocolError("Telegram getUpdates schema changed")
        handled = 0
        for item in updates:
            if not isinstance(item, dict) or not isinstance(item.get("update_id"), int):
                continue
            update_id = item["update_id"]
            message = self._parse_update(item)
            if message is not None:
                await handler(message)
                handled += 1
            self._offset = max(self._offset, update_id + 1)
            self._offset_store.save(self._offset)
        self.health.healthy = True
        self.health.last_error = None
        self._unhealthy_notified = False
        return handled

    async def run(
        self,
        handler: Callable[[InboundTextMessage], Awaitable[None]],
        on_unhealthy: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        delay = 1.0
        while not self.stop_event.is_set():
            try:
                await self.poll_once(handler)
                delay = 1.0
            except TelegramProtocolError as exc:
                self.health.healthy = False
                self.health.last_error = str(exc)
                if on_unhealthy is not None and not self._unhealthy_notified:
                    self._unhealthy_notified = True
                    try:
                        await on_unhealthy(self.health.last_error)
                    except Exception:
                        pass
                try:
                    await asyncio.wait_for(self.stop_event.wait(), timeout=delay)
                except TimeoutError:
                    pass
                delay = min(delay * 2, 60.0)

    async def shutdown(self) -> None:
        self.stop_event.set()
        self._offset_store.save(self._offset)
        await self.client.aclose()

    async def send_text(self, recipient_id: str, text: str, *, request_id: str) -> None:
        del request_id  # Telegram Bot API does not accept a caller request ID.
        if len(text) > 4096:
            raise TelegramProtocolError("Telegram text exceeds the supported limit")
        try:
            chat_id = int(recipient_id)
        except ValueError as exc:
            raise TelegramProtocolError("Telegram recipient is invalid") from exc
        await self._call("sendMessage", {"chat_id": chat_id, "text": text})
