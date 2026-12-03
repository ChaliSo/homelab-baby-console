from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Protocol

from weixin_ha_bridge.domain.extensions import MessageChannelAdapter

if TYPE_CHECKING:
    from weixin_ha_bridge.domain.wechat import InboundTextMessage


# Compatibility name retained for existing application code and third-party adapters.
MessageAdapter = MessageChannelAdapter
WeChatAdapter = MessageChannelAdapter


class PollingMessageAdapter(MessageAdapter, Protocol):
    """A transport which owns an inbound long-poll lifecycle."""

    async def run(
        self,
        handler: Callable[["InboundTextMessage"], Awaitable[None]],
        on_unhealthy: Callable[[str], Awaitable[None]] | None = None,
    ) -> None: ...

    async def shutdown(self) -> None: ...


class BabyBuddyReadClient(Protocol):
    async def latest_summary(self, child_id: str, *, request_id: str) -> str: ...


class BabyBuddyWriteClient(Protocol):
    async def record_event(self, event: str, *, request_id: str) -> None: ...


class HomeAssistantReadClient(Protocol):
    async def state_of(self, entity_id: str, *, request_id: str) -> str: ...
