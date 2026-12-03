import hmac
import json
import time
from dataclasses import dataclass
from typing import Any

import httpx

from weixin_ha_bridge.domain.ports import MessageAdapter
from weixin_ha_bridge.domain.wechat import InboundTextMessage


class FeishuProtocolError(Exception):
    """A redacted Feishu authentication, transport, or schema failure."""


class FeishuVerificationError(FeishuProtocolError):
    """The callback did not authenticate as the configured Feishu app."""


@dataclass(frozen=True, slots=True)
class FeishuEventResult:
    challenge: str | None = None
    message: InboundTextMessage | None = None


class FeishuAdapter(MessageAdapter):
    """Feishu custom-app adapter: unencrypted v2 callbacks and private text only."""

    _TOKEN_PATH = "open-apis/auth/v3/tenant_access_token/internal/"
    _MESSAGE_PATH = "open-apis/im/v1/messages"

    def __init__(
        self,
        base_url: str,
        app_id: str,
        app_secret: str,
        verification_token: str,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not all((app_id, app_secret, verification_token)):
            raise FeishuProtocolError("Feishu application configuration is incomplete")
        self._app_id = app_id
        self._app_secret = app_secret
        self._verification_token = verification_token
        self._access_token: str | None = None
        self._access_token_expiry = 0.0
        self.client = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/", timeout=timeout_seconds, transport=transport
        )

    def __repr__(self) -> str:
        return "FeishuAdapter(app_secret=[REDACTED], verification_token=[REDACTED])"

    def _verify(self, supplied: object) -> None:
        if not isinstance(supplied, str) or not hmac.compare_digest(
            supplied, self._verification_token
        ):
            raise FeishuVerificationError("Feishu event verification failed")

    def parse_event(self, payload: dict[str, Any]) -> FeishuEventResult:
        if "encrypt" in payload:
            raise FeishuProtocolError("encrypted Feishu callbacks are not enabled")
        if payload.get("type") == "url_verification":
            self._verify(payload.get("token"))
            challenge = payload.get("challenge")
            if not isinstance(challenge, str) or not challenge:
                raise FeishuProtocolError("Feishu challenge schema changed")
            return FeishuEventResult(challenge=challenge)

        header = payload.get("header")
        event = payload.get("event")
        if not isinstance(header, dict) or not isinstance(event, dict):
            raise FeishuProtocolError("Feishu event schema changed")
        self._verify(header.get("token"))
        if header.get("app_id") not in (None, self._app_id):
            raise FeishuProtocolError("Feishu event application mismatch")
        if header.get("event_type") != "im.message.receive_v1":
            return FeishuEventResult()
        event_id = header.get("event_id")
        sender = event.get("sender")
        message = event.get("message")
        if (
            not isinstance(event_id, str)
            or not event_id
            or not isinstance(sender, dict)
            or not isinstance(message, dict)
        ):
            raise FeishuProtocolError("Feishu message event schema changed")
        if message.get("chat_type") != "p2p" or message.get("message_type") != "text":
            return FeishuEventResult()
        sender_id = sender.get("sender_id")
        if not isinstance(sender_id, dict) or not isinstance(sender_id.get("open_id"), str):
            raise FeishuProtocolError("Feishu sender schema changed")
        content = message.get("content")
        if not isinstance(content, str):
            raise FeishuProtocolError("Feishu message content schema changed")
        try:
            decoded = json.loads(content)
        except ValueError as exc:
            raise FeishuProtocolError("Feishu text content is invalid") from exc
        text = decoded.get("text") if isinstance(decoded, dict) else None
        if not isinstance(text, str) or not text:
            return FeishuEventResult()
        return FeishuEventResult(
            message=InboundTextMessage(
                message_id=f"feishu:{event_id}",
                sender_id=sender_id["open_id"],
                text=text,
                channel="feishu",
            )
        )

    async def _tenant_access_token(self) -> str:
        if self._access_token is not None and time.monotonic() < self._access_token_expiry:
            return self._access_token
        try:
            response = await self.client.post(
                self._TOKEN_PATH,
                json={"app_id": self._app_id, "app_secret": self._app_secret},
            )
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise FeishuProtocolError("Feishu authentication transport error") from exc
        if (
            not isinstance(body, dict)
            or body.get("code") != 0
            or not isinstance(body.get("tenant_access_token"), str)
            or not isinstance(body.get("expire"), int)
        ):
            raise FeishuProtocolError("Feishu authentication rejected or schema changed")
        self._access_token = body["tenant_access_token"]
        self._access_token_expiry = time.monotonic() + max(body["expire"] - 300, 0)
        return self._access_token

    async def send_text(self, recipient_id: str, text: str, *, request_id: str) -> None:
        token = await self._tenant_access_token()
        try:
            response = await self.client.post(
                self._MESSAGE_PATH,
                params={"receive_id_type": "open_id"},
                headers={"Authorization": f"Bearer {token}", "X-Request-ID": request_id},
                json={
                    "receive_id": recipient_id,
                    "msg_type": "text",
                    "content": json.dumps({"text": text}, ensure_ascii=False),
                },
            )
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise FeishuProtocolError("Feishu send transport error") from exc
        if not isinstance(body, dict) or body.get("code") != 0:
            raise FeishuProtocolError("Feishu rejected the message or response schema changed")

    async def aclose(self) -> None:
        await self.client.aclose()
