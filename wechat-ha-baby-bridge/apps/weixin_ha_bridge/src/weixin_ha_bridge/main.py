import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import cast

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from homelab_common.errors import ApplicationError
from homelab_common.models import ErrorResponse
from homelab_common.request_id import RequestIdMiddleware, request_id_from
from weixin_ha_bridge.adapters.baby_buddy import FakeBabyBuddyClient, HttpBabyBuddyClient
from weixin_ha_bridge.adapters.database import (
    load_router_config_cache,
    make_session_factory,
    save_router_config_cache,
)
from weixin_ha_bridge.adapters.fake_wechat import FakeWeChatAdapter
from weixin_ha_bridge.adapters.feishu import FeishuAdapter, FeishuProtocolError
from weixin_ha_bridge.adapters.home_assistant import (
    FakeHomeAssistantReadClient,
    HttpHomeAssistantReadClient,
)
from weixin_ha_bridge.adapters.router_config import (
    HttpRouterConfigClient,
    RouterConfigUnavailable,
)
from weixin_ha_bridge.adapters.telegram import (
    TelegramAdapter,
    TelegramOffsetStore,
    TelegramProtocolError,
)
from weixin_ha_bridge.adapters.wechat_ilink import EncryptedIlinkStateStore, IlinkWeChatAdapter
from weixin_ha_bridge.api.routes import router
from weixin_ha_bridge.application.agent_client import (
    AgentGateway,
    DisabledAgentGateway,
    HttpAgentGateway,
)
from weixin_ha_bridge.application.baby_buddy_notifications import (
    BabyBuddyNotificationPoller,
    RecordCursorStore,
)
from weixin_ha_bridge.application.baby_buddy_write import (
    BabyBuddyWriteService,
    SqlAlchemyIdempotencyStore,
    WritePolicy,
)
from weixin_ha_bridge.application.circuit_breaker import CircuitBreaker
from weixin_ha_bridge.application.ha_events import HaEventService
from weixin_ha_bridge.application.inbound_messages import InboundMessageService
from weixin_ha_bridge.application.notifications import NotificationService
from weixin_ha_bridge.application.rate_limit import InMemoryRateLimiter
from weixin_ha_bridge.application.wechat_binding import WeChatBindingService
from weixin_ha_bridge.config import Settings
from weixin_ha_bridge.domain.baby_buddy import BabyBuddyClient
from weixin_ha_bridge.domain.extensions import (
    Capability,
    ExtensionHealth,
    ExtensionKind,
    ExtensionMetadata,
    ExtensionRegistry,
    HealthState,
    RouteEngine,
)
from weixin_ha_bridge.domain.models import AuthenticatedUser, UserRole
from weixin_ha_bridge.domain.ports import HomeAssistantReadClient
from weixin_ha_bridge.domain.routing import DeterministicRouter
from weixin_ha_bridge.logging import configure_logging
from weixin_ha_bridge.runtime_config import RuntimeConfigError, load_runtime_config


async def application_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApplicationError)
    logging.getLogger(__name__).warning(
        "application_error request_id=%s code=%s", request_id_from(request), exc.code
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            error=exc.code, message=exc.message, request_id=request_id_from(request)
        ).model_dump(),
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        environment_settings = Settings()
        try:
            overrides = load_runtime_config(
                environment_settings.runtime_config_path,
                (
                    environment_settings.runtime_config_key.get_secret_value()
                    if environment_settings.runtime_config_key
                    else None
                ),
            )
        except RuntimeConfigError:
            logging.getLogger(__name__).exception("runtime settings could not be loaded")
            overrides = {}
        resolved_settings = Settings(**overrides)
    else:
        resolved_settings = settings
    configure_logging(resolved_settings.log_level, resolved_settings.log_path)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        cached_router_config = load_router_config_cache(application.state.sessions)
        application.state.router_config = cached_router_config
        application.state.router_engine.set_config(
            cached_router_config.payload if cached_router_config else None
        )
        application.state.router_config_source = (
            "last-known-good" if cached_router_config else "none"
        )
        router_config_client = application.state.router_config_client
        if router_config_client is not None:

            async def refresh_router_config() -> bool:
                try:
                    published = await router_config_client.fetch_published()
                except RouterConfigUnavailable:
                    return False
                current = application.state.router_config
                if current is None or current.checksum != published.checksum:
                    save_router_config_cache(application.state.sessions, published)
                    application.state.router_config = published
                    application.state.router_config_source = "published"
                    application.state.router_engine.set_config(published.payload)
                elif application.state.router_config_source != "published":
                    application.state.router_config_source = "published"
                return True

            loaded_published = await refresh_router_config()
            if not loaded_published and cached_router_config is None:
                application.state.ready = False
                application.state.startup_errors.append(
                    "published router config unavailable and no last-known-good cache exists"
                )

            async def poll_router_config() -> None:
                while True:
                    await asyncio.sleep(application.state.settings.router_config_poll_seconds)
                    await refresh_router_config()

            application.state.router_config_task = asyncio.create_task(poll_router_config())
        polling_adapter = application.state.polling_adapter
        if polling_adapter is not None:

            async def alert_admin(error: str) -> None:
                del error
                # This is best-effort: when the selected channel itself is down it may be
                # delivered when the transport recovers, but never blocks retry.
                admin = application.state.settings.effective_admin_user_id
                if admin is None:
                    return
                await application.state.notification_service.notify(
                    AuthenticatedUser(admin, UserRole.ADMIN),
                    admin,
                    "write_failed",
                    {},
                    "message-channel-unhealthy-alert",
                )

            application.state.message_poll_task = asyncio.create_task(
                polling_adapter.run(application.state.inbound_message_service.handle, alert_admin)
            )
        notification_poller = application.state.baby_buddy_notification_poller
        if notification_poller is not None:
            application.state.baby_buddy_notification_task = asyncio.create_task(
                notification_poller.run()
            )
        try:
            yield
        finally:
            router_config_task = getattr(application.state, "router_config_task", None)
            if router_config_task is not None:
                router_config_task.cancel()
                with suppress(asyncio.CancelledError):
                    await router_config_task
            notification_poller = application.state.baby_buddy_notification_poller
            if notification_poller is not None:
                await notification_poller.shutdown()
                await application.state.baby_buddy_notification_task
            if polling_adapter is not None:
                await polling_adapter.shutdown()
                task = getattr(application.state, "message_poll_task", None)
                if task is not None:
                    await task
            elif isinstance(application.state.wechat_adapter, FeishuAdapter):
                await application.state.wechat_adapter.aclose()
            for client in (
                application.state.baby_buddy_client,
                application.state.home_assistant_client,
                application.state.agent_gateway,
                application.state.router_config_client,
            ):
                close = getattr(client, "aclose", None)
                if close is not None:
                    await close()

    application = FastAPI(title=resolved_settings.app_name, lifespan=lifespan)
    application.state.settings = resolved_settings
    sessions = make_session_factory(resolved_settings.database_url)
    application.state.sessions = sessions
    application.state.ready = True
    application.state.startup_errors = []
    application.state.wechat_adapter = FakeWeChatAdapter()
    application.state.polling_adapter = None
    application.state.active_message_channel = resolved_settings.message_channel
    application.state.router_config = None
    application.state.router_config_source = "none"
    application.state.router_config_client = None
    application.state.router_engine = DeterministicRouter()
    application.state.ilink_qr_sessions = {}
    application.state.baby_buddy_notification_poller = None
    application.state.extension_registry = ExtensionRegistry()
    if resolved_settings.runtime_mode == "production" and (
        resolved_settings.baby_buddy_token is None
        or resolved_settings.ha_webhook_token is None
        or resolved_settings.message_channel == "fake"
    ):
        application.state.ready = False
        application.state.startup_errors.append(
            "required production integration configuration missing"
        )
    if resolved_settings.message_channel == "ilink":
        if resolved_settings.weixin_state_key is None:
            application.state.ready = False
            application.state.startup_errors.append("iLink state encryption key is missing")
        else:
            try:
                state_store = EncryptedIlinkStateStore(
                    Path(resolved_settings.weixin_state_path),
                    resolved_settings.weixin_state_key.get_secret_value(),
                )
                state = state_store.load()
                if resolved_settings.weixin_token is None and state.credentials is None:
                    application.state.ready = False
                    application.state.startup_errors.append(
                        "iLink is not connected; run setup-wechat"
                    )
                    raise RuntimeError("iLink QR setup required")
                application.state.wechat_adapter = IlinkWeChatAdapter(
                    resolved_settings.weixin_base_url,
                    (
                        resolved_settings.weixin_token.get_secret_value()
                        if resolved_settings.weixin_token is not None
                        else None
                    ),
                    state_store,
                    resolved_settings.request_timeout_seconds,
                )
                application.state.ilink_adapter = application.state.wechat_adapter
                application.state.polling_adapter = application.state.wechat_adapter
            except Exception:
                application.state.ready = False
                application.state.startup_errors.append("iLink adapter could not be initialized")
    elif resolved_settings.message_channel == "telegram":
        if resolved_settings.telegram_bot_token is None:
            application.state.ready = False
            application.state.startup_errors.append("Telegram bot token is missing")
        else:
            try:
                application.state.wechat_adapter = TelegramAdapter(
                    resolved_settings.telegram_api_base_url,
                    resolved_settings.telegram_bot_token.get_secret_value(),
                    TelegramOffsetStore(Path(resolved_settings.telegram_state_path)),
                    resolved_settings.request_timeout_seconds,
                    resolved_settings.telegram_poll_timeout_seconds,
                )
                application.state.polling_adapter = application.state.wechat_adapter
            except TelegramProtocolError:
                application.state.ready = False
                application.state.startup_errors.append("Telegram adapter could not be initialized")
    elif resolved_settings.message_channel == "feishu":
        if (
            resolved_settings.feishu_app_id is None
            or resolved_settings.feishu_app_secret is None
            or resolved_settings.feishu_verification_token is None
        ):
            application.state.ready = False
            application.state.startup_errors.append("Feishu application configuration is missing")
        else:
            try:
                application.state.wechat_adapter = FeishuAdapter(
                    resolved_settings.feishu_base_url,
                    resolved_settings.feishu_app_id,
                    resolved_settings.feishu_app_secret.get_secret_value(),
                    resolved_settings.feishu_verification_token.get_secret_value(),
                    resolved_settings.request_timeout_seconds,
                )
                application.state.feishu_adapter = application.state.wechat_adapter
            except FeishuProtocolError:
                application.state.ready = False
                application.state.startup_errors.append("Feishu adapter could not be initialized")
    application.state.notification_service = NotificationService(
        sessions, application.state.wechat_adapter
    )
    application.state.rate_limiter = InMemoryRateLimiter(
        resolved_settings.api_rate_limit_per_minute
    )
    application.state.ha_webhook_token = (
        resolved_settings.ha_webhook_token.get_secret_value()
        if resolved_settings.ha_webhook_token is not None
        else None
    )
    application.state.agent_circuit_breaker = CircuitBreaker()
    baby_client: BabyBuddyClient = FakeBabyBuddyClient()
    if resolved_settings.baby_buddy_token is not None:
        baby_client = HttpBabyBuddyClient(
            resolved_settings.baby_buddy_base_url,
            resolved_settings.baby_buddy_token.get_secret_value(),
            resolved_settings.baby_buddy_child_id,
            resolved_settings.baby_buddy_timeout_seconds,
            resolved_settings.timezone,
        )
    application.state.baby_buddy_client = baby_client
    if (
        resolved_settings.baby_buddy_notifications_enabled
        and resolved_settings.baby_buddy_token is not None
        and resolved_settings.effective_admin_user_id is not None
    ):
        application.state.baby_buddy_notification_poller = BabyBuddyNotificationPoller(
            baby_client,
            application.state.notification_service,
            resolved_settings.effective_admin_user_id,
            RecordCursorStore(Path(resolved_settings.baby_buddy_notification_state_path)),
            resolved_settings.baby_buddy_notification_poll_seconds,
        )
    if resolved_settings.router_config_enabled:
        if resolved_settings.baby_buddy_token is None:
            application.state.ready = False
            application.state.startup_errors.append("router config token is missing")
        else:
            application.state.router_config_client = HttpRouterConfigClient(
                resolved_settings.baby_buddy_base_url,
                resolved_settings.baby_buddy_token.get_secret_value(),
                resolved_settings.router_config_path,
                resolved_settings.baby_buddy_timeout_seconds,
            )
    home_assistant: HomeAssistantReadClient = FakeHomeAssistantReadClient({})
    if resolved_settings.ha_token is not None:
        home_assistant = HttpHomeAssistantReadClient(
            resolved_settings.ha_base_url,
            resolved_settings.ha_token.get_secret_value(),
            resolved_settings.ha_allowed_entity_ids,
            resolved_settings.request_timeout_seconds,
        )
    application.state.home_assistant_client = home_assistant
    writer = BabyBuddyWriteService(
        baby_client,
        SqlAlchemyIdempotencyStore(sessions),
        WritePolicy(
            resolved_settings.baby_buddy_feeding_ml_min,
            resolved_settings.baby_buddy_feeding_ml_max,
            resolved_settings.baby_buddy_temperature_c_min,
            resolved_settings.baby_buddy_temperature_c_max,
        ),
    )
    agent: AgentGateway = DisabledAgentGateway()
    agent_health = ExtensionHealth(HealthState.DISABLED, "provider is disabled")
    if (
        resolved_settings.agent_provider != "disabled"
        and resolved_settings.agent_runner_url
        and resolved_settings.agent_runner_token
    ):
        agent = HttpAgentGateway(
            resolved_settings.agent_runner_url,
            resolved_settings.agent_runner_token.get_secret_value(),
            resolved_settings.agent_runner_timeout_seconds,
            application.state.agent_circuit_breaker,
            resolved_settings.agent_provider,
        )
        agent_health = ExtensionHealth(HealthState.DEGRADED, "provider has not been probed")
    elif resolved_settings.agent_provider != "disabled":
        agent_health = ExtensionHealth(HealthState.OFFLINE, "provider credentials are missing")
    application.state.agent_gateway = agent
    registry = application.state.extension_registry
    channel_initialized = resolved_settings.message_channel == "fake" or not isinstance(
        application.state.wechat_adapter, FakeWeChatAdapter
    )
    registry.register(
        ExtensionMetadata(
            f"channel:{resolved_settings.message_channel}",
            ExtensionKind.MESSAGE_CHANNEL,
            frozenset({Capability.MESSAGE_SEND, Capability.MESSAGE_RECEIVE}),
        ),
        application.state.wechat_adapter,
        ExtensionHealth(
            HealthState.HEALTHY if channel_initialized else HealthState.OFFLINE,
            None if channel_initialized else "channel configuration is incomplete",
        ),
    )
    registry.register(
        ExtensionMetadata(
            "router:deterministic",
            ExtensionKind.ROUTE_ENGINE,
            frozenset({Capability.ROUTE_DETERMINISTIC}),
        ),
        application.state.router_engine,
        ExtensionHealth(HealthState.HEALTHY),
    )
    registry.register(
        ExtensionMetadata(
            "baby-data:baby-buddy",
            ExtensionKind.BABY_DATA,
            frozenset({Capability.BABY_READ, Capability.BABY_WRITE}),
        ),
        baby_client,
        ExtensionHealth(
            HealthState.DEGRADED if resolved_settings.baby_buddy_token else HealthState.HEALTHY,
            "remote provider has not been probed" if resolved_settings.baby_buddy_token else None,
        ),
    )
    registry.register(
        ExtensionMetadata(
            f"agent:{resolved_settings.agent_provider}",
            ExtensionKind.AGENT_PROVIDER,
            (
                frozenset()
                if resolved_settings.agent_provider == "disabled"
                else frozenset({Capability.AGENT_ASK})
            ),
        ),
        agent,
        agent_health,
    )
    route_engine = cast(
        RouteEngine,
        registry.require("router:deterministic", Capability.ROUTE_DETERMINISTIC),
    )
    application.state.inbound_message_service = InboundMessageService(
        sessions,
        application.state.wechat_adapter,
        WeChatBindingService(
            sessions,
            resolved_settings.effective_allowed_user_ids,
            {
                user_id: UserRole(role)
                for user_id, role in resolved_settings.effective_allowed_user_roles.items()
            },
        ),
        route_engine,
        baby_client,
        writer,
        agent,
        application.state.notification_service,
        resolved_settings.message_writes_enabled,
        resolved_settings.timezone,
        resolved_settings.feeding_interval_minutes,
    )
    application.state.ha_event_service = HaEventService(
        writer, application.state.notification_service, resolved_settings.effective_admin_user_id
    )
    application.add_middleware(RequestIdMiddleware)
    application.add_exception_handler(ApplicationError, application_error_handler)
    application.include_router(router)
    return application


app = create_app()
