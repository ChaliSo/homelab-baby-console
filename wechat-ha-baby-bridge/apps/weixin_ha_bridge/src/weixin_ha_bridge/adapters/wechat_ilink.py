import asyncio
import base64
import json
import os
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from secrets import randbits
from typing import Any

import httpx
from cryptography.fernet import Fernet, InvalidToken

from weixin_ha_bridge.domain.ports import WeChatAdapter
from weixin_ha_bridge.domain.wechat import InboundTextMessage


class IlinkProtocolError(Exception):
    """An iLink transport, session, or schema error safe to expose to operators."""


@dataclass
class IlinkCredentials:
    """Credentials issued only after the account owner confirms QR login."""

    account_id: str
    token: str
    base_url: str
    scanned_user_id: str


@dataclass
class IlinkQrSession:
    qrcode: str
    qrcode_url: str
    base_url: str


@dataclass
class IlinkState:
    cursor: str = ""
    context_tokens: dict[str, str] = field(default_factory=dict)
    processed_ids: list[str] = field(default_factory=list)
    credentials: IlinkCredentials | None = None


class EncryptedIlinkStateStore:
    """Fernet-encrypted iLink state, including credentials and reply context."""

    def __init__(self, path: Path, key: str) -> None:
        self.path = path
        self.fernet = Fernet(key.encode("ascii"))

    def load(self) -> IlinkState:
        if not self.path.exists():
            return IlinkState()
        try:
            raw = self.fernet.decrypt(self.path.read_bytes())
            payload = json.loads(raw)
            credentials = payload.get("credentials")
            if credentials is not None:
                if not isinstance(credentials, dict):
                    raise ValueError("invalid credentials")
                payload["credentials"] = IlinkCredentials(**credentials)
            return IlinkState(**payload)
        except (InvalidToken, OSError, ValueError, TypeError) as exc:
            raise IlinkProtocolError("encrypted iLink state cannot be read") from exc

    def save(self, state: IlinkState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        encrypted = self.fernet.encrypt(json.dumps(asdict(state), separators=(",", ":")).encode())
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_bytes(encrypted)
        os.chmod(temporary, 0o600)
        temporary.replace(self.path)
        os.chmod(self.path, 0o600)


class IlinkQrLogin:
    """QR-login flow isolated from message polling and domain code.

    QR values and issued credentials are treated as secrets: callers may display
    the returned URL locally, but this class never logs either value.
    """

    _QR_PATH = "ilink/bot/get_bot_qrcode"
    _STATUS_PATH = "ilink/bot/get_qrcode_status"

    def __init__(self, base_url: str, timeout_seconds: float = 40) -> None:
        self.base_url = base_url.rstrip("/")
        self.client = httpx.AsyncClient(base_url=self.base_url + "/", timeout=timeout_seconds)

    async def start(self, *, bot_type: str = "3") -> IlinkQrSession:
        try:
            response = await self.client.post(
                self._QR_PATH, params={"bot_type": bot_type}, json={"local_token_list": []}
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise IlinkProtocolError("iLink QR request failed") from exc
        if not isinstance(payload, dict):
            raise IlinkProtocolError("iLink QR response schema changed")
        qrcode = payload.get("qrcode")
        qrcode_url = payload.get("qrcode_img_content")
        if (
            not isinstance(qrcode, str)
            or not qrcode
            or not isinstance(qrcode_url, str)
            or not qrcode_url
        ):
            raise IlinkProtocolError("iLink QR response is incomplete")
        return IlinkQrSession(qrcode=qrcode, qrcode_url=qrcode_url, base_url=self.base_url)

    async def status(self, session: IlinkQrSession) -> tuple[str, IlinkCredentials | None, str]:
        try:
            response = await self.client.get(self._STATUS_PATH, params={"qrcode": session.qrcode})
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise IlinkProtocolError("iLink QR status request failed") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("status"), str):
            raise IlinkProtocolError("iLink QR status response schema changed")
        status = payload["status"]
        if status == "scaned_but_redirect":
            redirect = payload.get("redirect_host")
            if not isinstance(redirect, str) or not redirect.startswith("https://"):
                raise IlinkProtocolError("iLink QR redirect is invalid")
            await self.client.aclose()
            self.base_url = redirect.rstrip("/")
            self.client = httpx.AsyncClient(base_url=self.base_url + "/", timeout=40)
            return status, None, self.base_url
        if status != "confirmed":
            return status, None, self.base_url
        token = payload.get("bot_token")
        account_id = payload.get("ilink_bot_id")
        scanned_user_id = payload.get("ilink_user_id")
        base_url = payload.get("baseurl", self.base_url)
        if not all(
            isinstance(value, str) and value
            for value in (token, account_id, scanned_user_id, base_url)
        ):
            raise IlinkProtocolError("iLink confirmed login response is incomplete")
        assert isinstance(token, str)
        assert isinstance(account_id, str)
        assert isinstance(scanned_user_id, str)
        assert isinstance(base_url, str)
        return (
            status,
            IlinkCredentials(
                account_id=account_id,
                token=token,
                base_url=base_url.rstrip("/"),
                scanned_user_id=scanned_user_id,
            ),
            self.base_url,
        )

    async def aclose(self) -> None:
        await self.client.aclose()


class IlinkHealth:
    def __init__(self) -> None:
        self.healthy = False
        self.last_error: str | None = None


class IlinkWeChatAdapter(WeChatAdapter):
    """Private-text-only iLink adapter. Protocol variability is contained here."""

    _UPDATES_PATH = "ilink/bot/getupdates"
    _SEND_PATH = "ilink/bot/sendmessage"

    def __init__(
        self,
        base_url: str,
        token: str | None,
        state_store: EncryptedIlinkStateStore,
        timeout_seconds: float = 40,
    ) -> None:
        self.state_store = state_store
        self.state = state_store.load()
        credentials = self.state.credentials
        resolved_token = token or (credentials.token if credentials is not None else None)
        resolved_base_url = (
            credentials.base_url if credentials is not None and token is None else base_url
        )
        if resolved_token is None:
            raise IlinkProtocolError("iLink is not connected; run setup-wechat")
        self.health = IlinkHealth()
        self._unhealthy_notified = False
        self.stop_event = asyncio.Event()
        self.client = httpx.AsyncClient(
            base_url=resolved_base_url.rstrip("/") + "/", timeout=timeout_seconds
        )
        self._token = resolved_token

    def _headers(self) -> dict[str, str]:
        uin = base64.b64encode(randbits(32).to_bytes(4, "big")).decode()
        return {
            "AuthorizationType": "ilink_bot_token",
            "Authorization": f"Bearer {self._token}",
            "X-WECHAT-UIN": uin,
        }

    async def _post(
        self, path: str, payload: dict[str, Any], *, request_id: str | None = None
    ) -> dict[str, Any]:
        headers = self._headers()
        if request_id is not None:
            headers["X-Request-ID"] = request_id
        try:
            response = await self.client.post(path, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise IlinkProtocolError("iLink transport or response error") from exc
        if not isinstance(data, dict):
            raise IlinkProtocolError("iLink response schema changed")
        if data.get("ret", 0) != 0:
            raise IlinkProtocolError("iLink rejected the request or session expired")
        return data

    @staticmethod
    def _messages(response: dict[str, Any]) -> list[dict[str, Any]]:
        value = response.get("msgs")
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        return []

    @staticmethod
    def _parse_text(item: dict[str, Any]) -> InboundTextMessage | None:
        message_id = item.get("message_id") or item.get("msg_id")
        sender_id = item.get("from_user_id")
        context_token = item.get("context_token")
        item_list = item.get("item_list")
        if not isinstance(item_list, list):
            return None
        text = next(
            (
                child.get("text_item", {}).get("text")
                for child in item_list
                if isinstance(child, dict)
                and child.get("type") == 1
                and isinstance(child.get("text_item"), dict)
            ),
            None,
        )
        if message_id is None or not isinstance(sender_id, str) or not sender_id:
            return None
        if (
            not isinstance(text, str)
            or not text
            or not isinstance(context_token, str)
            or not context_token
        ):
            return None
        if item.get("message_type") not in (None, 1) or item.get("group_id"):
            return None
        return InboundTextMessage(str(message_id), sender_id, text, context_token)

    async def poll_once(self, handler: Callable[[InboundTextMessage], Awaitable[None]]) -> int:
        response = await self._post(
            self._UPDATES_PATH,
            {"get_updates_buf": self.state.cursor},
            request_id=f"ilink-poll:{self.state.cursor or 'initial'}",
        )
        cursor = response.get("get_updates_buf")
        if isinstance(cursor, str):
            self.state.cursor = cursor
        handled = 0
        for item in self._messages(response):
            message = self._parse_text(item)
            if message is None or message.message_id in self.state.processed_ids:
                continue
            self.state.context_tokens[message.sender_id] = message.context_token
            self.state.processed_ids = (self.state.processed_ids + [message.message_id])[-1000:]
            await handler(message)
            handled += 1
        self.state_store.save(self.state)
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
            except IlinkProtocolError as exc:
                self.health.healthy = False
                self.health.last_error = str(exc)
                if on_unhealthy is not None and not self._unhealthy_notified:
                    self._unhealthy_notified = True
                    try:
                        await on_unhealthy(self.health.last_error)
                    except Exception:
                        pass
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60.0)

    async def shutdown(self) -> None:
        self.stop_event.set()
        self.state_store.save(self.state)
        await self.client.aclose()

    async def send_text(self, recipient_id: str, text: str, *, request_id: str) -> None:
        context_token = self.state.context_tokens.get(recipient_id)
        if context_token is None:
            raise IlinkProtocolError("cannot send without a cached context token")
        await self._post(
            self._SEND_PATH,
            {
                "msg": {
                    "to_user_id": recipient_id,
                    "context_token": context_token,
                    "item_list": [{"type": 1, "text_item": {"text": text}}],
                }
            },
            request_id=request_id,
        )
