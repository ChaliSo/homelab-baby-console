"""Stable extension contracts for message routing and optional providers.

The registry is deliberately small: it validates capabilities when an adapter
is registered and exposes health metadata, but it never participates in route
selection.  This keeps deterministic routing independent from provider choice.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol, runtime_checkable

from weixin_ha_bridge.domain.baby_buddy import BabyBuddyReadClient, BabyBuddyWriteClient
from weixin_ha_bridge.domain.routing import RouteDecision


class Capability(StrEnum):
    MESSAGE_SEND = "message.send"
    MESSAGE_RECEIVE = "message.receive"
    ROUTE_DETERMINISTIC = "route.deterministic"
    BABY_READ = "baby.read"
    BABY_WRITE = "baby.write"
    AGENT_ASK = "agent.ask"


class ExtensionKind(StrEnum):
    MESSAGE_CHANNEL = "message-channel"
    ROUTE_ENGINE = "route-engine"
    BABY_DATA = "baby-data"
    AGENT_PROVIDER = "agent-provider"


class HealthState(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    OFFLINE = "offline"
    DISABLED = "disabled"


@dataclass(frozen=True, slots=True)
class CapabilityMetadata:
    name: Capability
    description: str
    deterministic: bool


CAPABILITY_CATALOG: Mapping[Capability, CapabilityMetadata] = {
    Capability.MESSAGE_SEND: CapabilityMetadata(
        Capability.MESSAGE_SEND, "Send a private text reply", True
    ),
    Capability.MESSAGE_RECEIVE: CapabilityMetadata(
        Capability.MESSAGE_RECEIVE, "Receive private text messages", True
    ),
    Capability.ROUTE_DETERMINISTIC: CapabilityMetadata(
        Capability.ROUTE_DETERMINISTIC, "Route with deterministic rules", True
    ),
    Capability.BABY_READ: CapabilityMetadata(
        Capability.BABY_READ, "Read allowlisted Baby Buddy aggregates", True
    ),
    Capability.BABY_WRITE: CapabilityMetadata(
        Capability.BABY_WRITE, "Append allowlisted Baby Buddy records", True
    ),
    Capability.AGENT_ASK: CapabilityMetadata(
        Capability.AGENT_ASK, "Answer a complex question with minimized context", False
    ),
}


@dataclass(frozen=True, slots=True)
class ExtensionMetadata:
    name: str
    kind: ExtensionKind
    capabilities: frozenset[Capability]


@dataclass(frozen=True, slots=True)
class ExtensionHealth:
    state: HealthState
    detail: str | None = None


@runtime_checkable
class MessageChannelAdapter(Protocol):
    async def send_text(self, recipient_id: str, text: str, *, request_id: str) -> None: ...


@runtime_checkable
class RouteEngine(Protocol):
    def route(
        self, text: str, *, actor: str, occurred_at: datetime, message_id: str
    ) -> RouteDecision: ...


@runtime_checkable
class BabyDataProvider(BabyBuddyReadClient, BabyBuddyWriteClient, Protocol):
    """Read/write contract kept inside Bridge; Agent providers never receive it."""


@runtime_checkable
class AgentProvider(Protocol):
    async def ask(self, question: str, context: str, *, request_id: str) -> str: ...


class CapabilityRejected(ValueError):
    """Raised when an extension requests a capability that is not registered."""


_CONTRACTS: Mapping[ExtensionKind, type[object]] = {
    ExtensionKind.MESSAGE_CHANNEL: MessageChannelAdapter,
    ExtensionKind.ROUTE_ENGINE: RouteEngine,
    ExtensionKind.BABY_DATA: BabyDataProvider,
    ExtensionKind.AGENT_PROVIDER: AgentProvider,
}


@dataclass(slots=True)
class _RegistryEntry:
    metadata: ExtensionMetadata
    component: object
    health: ExtensionHealth


class ExtensionRegistry:
    def __init__(self) -> None:
        self._entries: dict[str, _RegistryEntry] = {}

    def register(
        self,
        metadata: ExtensionMetadata,
        component: object,
        health: ExtensionHealth,
    ) -> None:
        if not metadata.name or metadata.name in self._entries:
            raise ValueError(f"duplicate or empty extension name: {metadata.name!r}")
        unknown = set(metadata.capabilities) - set(CAPABILITY_CATALOG)
        if unknown:
            raise CapabilityRejected(f"unknown capabilities: {sorted(unknown)}")
        if not isinstance(component, _CONTRACTS[metadata.kind]):
            raise TypeError(
                f"{metadata.name!r} does not implement the {metadata.kind.value} contract"
            )
        self._entries[metadata.name] = _RegistryEntry(metadata, component, health)

    def require(self, name: str, capability: Capability | str) -> object:
        try:
            requested = Capability(capability)
        except ValueError as exc:
            raise CapabilityRejected(f"unknown capability: {capability}") from exc
        entry = self._entries.get(name)
        if entry is None or requested not in entry.metadata.capabilities:
            raise CapabilityRejected(f"{name!r} does not provide {requested.value}")
        return entry.component

    def update_health(self, name: str, health: ExtensionHealth) -> None:
        self._entries[name].health = health

    def snapshot(self) -> list[dict[str, object]]:
        return [
            {
                "name": entry.metadata.name,
                "kind": entry.metadata.kind.value,
                "capabilities": sorted(value.value for value in entry.metadata.capabilities),
                "health": entry.health.state.value,
                "detail": entry.health.detail,
            }
            for entry in sorted(self._entries.values(), key=lambda value: value.metadata.name)
        ]
