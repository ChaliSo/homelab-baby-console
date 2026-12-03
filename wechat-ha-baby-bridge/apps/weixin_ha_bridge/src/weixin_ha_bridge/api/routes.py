import base64
import hmac
import os
import signal
import time
import uuid
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any

import httpx
import qrcode
from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from qrcode.image.svg import SvgPathImage
from sqlalchemy import text

from homelab_common.errors import ApplicationError
from homelab_common.models import HealthResponse
from weixin_ha_bridge.adapters.fake_wechat import FakeWeChatAdapter
from weixin_ha_bridge.adapters.feishu import (
    FeishuAdapter,
    FeishuProtocolError,
    FeishuVerificationError,
)
from weixin_ha_bridge.adapters.wechat_ilink import (
    EncryptedIlinkStateStore,
    IlinkProtocolError,
    IlinkQrLogin,
)
from weixin_ha_bridge.application.ha_events import HaEventService
from weixin_ha_bridge.application.notifications import NotificationService
from weixin_ha_bridge.application.rate_limit import RateLimiter
from weixin_ha_bridge.domain.models import AuthenticatedUser
from weixin_ha_bridge.domain.wechat import InboundTextMessage
from weixin_ha_bridge.runtime_config import RuntimeConfigError, save_runtime_config

router = APIRouter()


class NotifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipient: str = Field(min_length=1, max_length=128)
    template: str = Field(min_length=1, max_length=64)
    data: dict[str, str] = Field(default_factory=dict)
    request_id: str = Field(min_length=1, max_length=128)


class NotifyResponse(BaseModel):
    request_id: str
    duplicate: bool
    status: str = "accepted"


class HaEventRequest(BaseModel):
    """Only fixed HA-originated event types are admitted; no arbitrary command channel."""

    model_config = ConfigDict(extra="forbid")
    event: str = Field(pattern="^(sleep_started|diaper_logged|feeding_completed|write_failed)$")
    request_id: str = Field(min_length=1, max_length=128)
    data: dict[str, str] = Field(default_factory=dict)


class HaEventResponse(BaseModel):
    request_id: str
    status: str = "accepted"


class FakeMessageRequest(BaseModel):
    """Local integration ingress; never enabled for a production runtime."""

    model_config = ConfigDict(extra="forbid")
    message_id: str = Field(min_length=1, max_length=128)
    sender_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=4000)


class FakeMessageResponse(BaseModel):
    message_id: str
    replies: list[str]


class RouterConfigStatusResponse(BaseModel):
    revision: int | None
    checksum: str | None
    source: str


class ExtensionsStatusResponse(BaseModel):
    extensions: list[dict[str, object]]


class RuntimeSettingsApply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_channel: str | None = Field(default=None, pattern="^(fake|ilink|telegram|feishu)$")
    telegram_bot_token: SecretStr | None = None
    telegram_api_base_url: str | None = None
    feishu_base_url: str | None = None
    feishu_app_id: str | None = None
    feishu_app_secret: SecretStr | None = None
    feishu_verification_token: SecretStr | None = None
    agent_provider: str | None = Field(
        default=None, pattern="^(disabled|antigravity|openclaw|hermes)$"
    )
    agent_runner_url: str | None = None
    agent_runner_token: SecretStr | None = None


class IlinkQrStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(min_length=1, max_length=64)


def service_from(request: Request) -> NotificationService:
    return request.app.state.notification_service  # type: ignore[no-any-return]


def rate_limiter_from(request: Request) -> RateLimiter:
    return request.app.state.rate_limiter  # type: ignore[no-any-return]


def ha_event_service_from(request: Request) -> HaEventService:
    return request.app.state.ha_event_service  # type: ignore[no-any-return]


def authenticate(
    service: Annotated[NotificationService, Depends(service_from)],
    authorization: Annotated[str | None, Header()] = None,
) -> AuthenticatedUser:
    if authorization is None or not authorization.startswith("Bearer "):
        raise ApplicationError("unauthorized", "authentication failed", 401)
    return service.authenticate(authorization.removeprefix("Bearer "))


def authenticate_settings_admin(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    expected = request.app.state.settings.settings_admin_token
    received = authorization.removeprefix("Bearer ") if authorization else ""
    if (
        expected is None
        or not received
        or not hmac.compare_digest(received, expected.get_secret_value())
    ):
        raise ApplicationError("unauthorized", "settings authentication failed", 401)


def _secret_is_set(value: SecretStr | None) -> bool:
    return bool(value and value.get_secret_value())


def _restart_process() -> None:
    time.sleep(0.35)
    os.kill(os.getpid(), signal.SIGTERM)


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(service="weixin-ha-bridge")


@router.get("/ready", response_model=HealthResponse)
async def ready(request: Request) -> HealthResponse:
    if not request.app.state.ready:
        raise ApplicationError("not_ready", "service dependencies are not ready", 503)
    poller = request.app.state.polling_adapter
    if poller is not None and not poller.health.healthy:
        raise ApplicationError("not_ready", "message channel long-poll is unhealthy", 503)
    try:
        with request.app.state.sessions() as session:
            session.execute(text("SELECT 1 FROM idempotency_keys LIMIT 1"))
    except Exception as exc:
        raise ApplicationError("not_ready", "database migration is not ready", 503) from exc
    return HealthResponse(service="weixin-ha-bridge")


@router.get("/api/router-config/status", response_model=RouterConfigStatusResponse)
async def router_config_status(request: Request) -> RouterConfigStatusResponse:
    config = request.app.state.router_config
    return RouterConfigStatusResponse(
        revision=config.revision if config is not None else None,
        checksum=config.checksum if config is not None else None,
        source=request.app.state.router_config_source,
    )


@router.get("/api/extensions/status", response_model=ExtensionsStatusResponse)
async def extensions_status(request: Request) -> ExtensionsStatusResponse:
    return ExtensionsStatusResponse(extensions=request.app.state.extension_registry.snapshot())


@router.get("/api/settings/status")
async def settings_status(
    request: Request,
    _: Annotated[None, Depends(authenticate_settings_admin)],
) -> dict[str, object]:
    settings = request.app.state.settings
    extensions = request.app.state.extension_registry.snapshot()
    agent_runner_reachable = False
    if settings.agent_runner_url:
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                response = await client.get(settings.agent_runner_url.rstrip("/") + "/health")
                agent_runner_reachable = response.status_code == 200
        except httpx.HTTPError:
            pass
    return {
        "ready": request.app.state.ready,
        "startup_errors": request.app.state.startup_errors,
        "channel": {
            "kind": settings.message_channel,
            "telegram_bot_token_set": _secret_is_set(settings.telegram_bot_token),
            "telegram_api_base_url": settings.telegram_api_base_url,
            "feishu_app_id_set": bool(settings.feishu_app_id),
            "feishu_app_secret_set": _secret_is_set(settings.feishu_app_secret),
            "feishu_verification_token_set": _secret_is_set(settings.feishu_verification_token),
            "feishu_base_url": settings.feishu_base_url,
            "ilink_connected": not isinstance(request.app.state.wechat_adapter, FakeWeChatAdapter)
            if settings.message_channel == "ilink"
            else False,
        },
        "agent": {
            "provider": settings.agent_provider,
            "runner_url": settings.agent_runner_url,
            "runner_token_set": _secret_is_set(settings.agent_runner_token),
            "runner_reachable": agent_runner_reachable,
        },
        "extensions": extensions,
    }


@router.post("/api/settings/apply")
async def settings_apply(
    payload: RuntimeSettingsApply,
    request: Request,
    background_tasks: BackgroundTasks,
    _: Annotated[None, Depends(authenticate_settings_admin)],
) -> dict[str, str]:
    current = request.app.state.settings
    values = payload.model_dump(exclude_none=True)
    for name in (
        "telegram_bot_token",
        "feishu_app_secret",
        "feishu_verification_token",
        "agent_runner_token",
    ):
        value = values.get(name)
        if isinstance(value, SecretStr):
            values[name] = value.get_secret_value()
    channel = values.get("message_channel", current.message_channel)
    if channel == "telegram" and not (
        values.get("telegram_bot_token") or _secret_is_set(current.telegram_bot_token)
    ):
        raise ApplicationError("invalid_settings", "Telegram bot token is required", 422)
    if channel == "feishu" and not all(
        (
            values.get("feishu_app_id") or current.feishu_app_id,
            values.get("feishu_app_secret") or _secret_is_set(current.feishu_app_secret),
            values.get("feishu_verification_token")
            or _secret_is_set(current.feishu_verification_token),
        )
    ):
        raise ApplicationError("invalid_settings", "Feishu credentials are incomplete", 422)
    provider = values.get("agent_provider", current.agent_provider)
    if provider != "disabled" and not all(
        (
            values.get("agent_runner_url") or current.agent_runner_url,
            values.get("agent_runner_token") or _secret_is_set(current.agent_runner_token),
        )
    ):
        raise ApplicationError("invalid_settings", "Agent runner URL and token are required", 422)
    key = current.runtime_config_key
    try:
        save_runtime_config(
            current.runtime_config_path,
            key.get_secret_value() if key else None,
            values,
        )
    except RuntimeConfigError as exc:
        raise ApplicationError("settings_unavailable", str(exc), 503) from exc
    background_tasks.add_task(_restart_process)
    return {"status": "restarting"}


@router.post("/api/settings/ilink/qr/start")
async def ilink_qr_start(
    request: Request,
    _: Annotated[None, Depends(authenticate_settings_admin)],
) -> dict[str, str]:
    login = IlinkQrLogin(request.app.state.settings.weixin_base_url)
    try:
        session = await login.start()
    except IlinkProtocolError as exc:
        await login.aclose()
        raise ApplicationError("ilink_setup_failed", str(exc), 503) from exc
    session_id = uuid.uuid4().hex
    request.app.state.ilink_qr_sessions[session_id] = (login, session)
    image = qrcode.make(session.qrcode_url, image_factory=SvgPathImage)
    output = BytesIO()
    image.save(output)
    qrcode_data_url = "data:image/svg+xml;base64," + base64.b64encode(output.getvalue()).decode(
        "ascii"
    )
    return {"session_id": session_id, "qrcode_url": qrcode_data_url}


@router.post("/api/settings/ilink/qr/status")
async def ilink_qr_status(
    payload: IlinkQrStatusRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    _: Annotated[None, Depends(authenticate_settings_admin)],
) -> dict[str, str]:
    value = request.app.state.ilink_qr_sessions.get(payload.session_id)
    if value is None:
        raise ApplicationError("ilink_session_missing", "QR session expired", 404)
    login, session = value
    try:
        status, credentials, _ = await login.status(session)
    except IlinkProtocolError as exc:
        raise ApplicationError("ilink_setup_failed", str(exc), 503) from exc
    if credentials is None:
        return {"status": status}
    settings = request.app.state.settings
    if settings.weixin_state_key is None:
        raise ApplicationError("settings_unavailable", "iLink state key is missing", 503)
    store = EncryptedIlinkStateStore(
        Path(settings.weixin_state_path),
        settings.weixin_state_key.get_secret_value(),
    )
    state = store.load()
    state.credentials = credentials
    store.save(state)
    save_runtime_config(
        settings.runtime_config_path,
        settings.runtime_config_key.get_secret_value() if settings.runtime_config_key else None,
        {"message_channel": "ilink", "weixin_base_url": credentials.base_url},
    )
    request.app.state.ilink_qr_sessions.pop(payload.session_id, None)
    await login.aclose()
    background_tasks.add_task(_restart_process)
    return {"status": "confirmed"}


@router.post("/api/channels/feishu/events")
async def feishu_event(
    payload: dict[str, Any], request: Request, background_tasks: BackgroundTasks
) -> dict[str, str]:
    """Authenticate and normalize Feishu callbacks; only P2P text reaches routing."""
    adapter = getattr(request.app.state, "feishu_adapter", None)
    if not isinstance(adapter, FeishuAdapter):
        raise ApplicationError("channel_disabled", "Feishu channel is not enabled", 404)
    try:
        result = adapter.parse_event(payload)
    except FeishuVerificationError as exc:
        raise ApplicationError("unauthorized", "Feishu event authentication failed", 401) from exc
    except FeishuProtocolError as exc:
        raise ApplicationError("invalid_event", "Feishu event is invalid", 400) from exc
    if result.challenge is not None:
        return {"challenge": result.challenge}
    if result.message is not None:
        background_tasks.add_task(request.app.state.inbound_message_service.handle, result.message)
    return {}


@router.post("/api/dev/fake-message", response_model=FakeMessageResponse)
async def fake_message(
    payload: FakeMessageRequest,
    request: Request,
    ingress_token: Annotated[str | None, Header(alias="X-Fake-Channel-Token")] = None,
) -> FakeMessageResponse:
    """Inject one private text into the Fake channel for local end-to-end tests."""

    settings = request.app.state.settings
    adapter = request.app.state.wechat_adapter
    expected = settings.fake_channel_ingress_token
    if (
        settings.runtime_mode != "development"
        or settings.message_channel != "fake"
        or not isinstance(adapter, FakeWeChatAdapter)
    ):
        raise ApplicationError("channel_disabled", "Fake channel ingress is not enabled", 404)
    if (
        expected is None
        or ingress_token is None
        or not hmac.compare_digest(ingress_token, expected.get_secret_value())
    ):
        raise ApplicationError("unauthorized", "Fake channel authentication failed", 401)

    start = len(adapter.sent)
    await request.app.state.inbound_message_service.handle(
        InboundTextMessage(
            message_id=payload.message_id,
            sender_id=payload.sender_id,
            text=payload.text,
            channel="fake",
        )
    )
    replies = [
        text
        for recipient, text, request_id in adapter.sent[start:]
        if recipient == payload.sender_id and request_id == payload.message_id
    ]
    return FakeMessageResponse(message_id=payload.message_id, replies=replies)


@router.get("/metrics")
async def metrics(request: Request) -> Response:
    breaker = request.app.state.agent_circuit_breaker
    return Response(
        f"bridge_agent_circuit_open {int(breaker.opened_at is not None)}\n",
        media_type="text/plain; version=0.0.4",
    )


@router.post("/api/notify", response_model=NotifyResponse)
async def notify(
    payload: NotifyRequest,
    request: Request,
    actor: Annotated[AuthenticatedUser, Depends(authenticate)],
    service: Annotated[NotificationService, Depends(service_from)],
    limiter: Annotated[RateLimiter, Depends(rate_limiter_from)],
) -> NotifyResponse:
    if not limiter.allow(actor.wechat_id):
        raise ApplicationError("rate_limited", "too many requests", 429)
    duplicate = await service.notify(
        actor, payload.recipient, payload.template, payload.data, payload.request_id
    )
    return NotifyResponse(request_id=payload.request_id, duplicate=duplicate)


@router.post("/api/ha/events", response_model=HaEventResponse)
async def ha_event(
    payload: HaEventRequest,
    request: Request,
    service: Annotated[HaEventService, Depends(ha_event_service_from)],
    webhook_token: Annotated[str | None, Header(alias="X-Bridge-Webhook-Token")] = None,
) -> HaEventResponse:
    expected = request.app.state.ha_webhook_token
    if (
        expected is None
        or webhook_token is None
        or not hmac.compare_digest(webhook_token, expected)
    ):
        raise ApplicationError("unauthorized", "webhook authentication failed", 401)
    await service.handle(payload.event, payload.data, request_id=payload.request_id)
    return HaEventResponse(request_id=payload.request_id)
