import json
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import httpx
import pytest
from fastapi.testclient import TestClient

from weixin_ha_bridge.adapters.database import create_schema
from weixin_ha_bridge.application.agent_client import HttpAgentGateway
from weixin_ha_bridge.application.circuit_breaker import CircuitBreaker
from weixin_ha_bridge.config import Settings
from weixin_ha_bridge.domain.extensions import (
    Capability,
    CapabilityRejected,
    ExtensionHealth,
    ExtensionKind,
    ExtensionMetadata,
    ExtensionRegistry,
    HealthState,
)
from weixin_ha_bridge.domain.routing import DeterministicRouter, RouteKind
from weixin_ha_bridge.main import create_app


class StubAgentProvider:
    async def ask(self, question: str, context: str, *, request_id: str) -> str:
        del question, context, request_id
        return "ok"


def test_registry_rejects_unknown_capability_by_default() -> None:
    registry = ExtensionRegistry()
    metadata = ExtensionMetadata(
        "third-party",
        ExtensionKind.AGENT_PROVIDER,
        cast(frozenset[Capability], frozenset({"agent.execute-shell"})),
    )

    with pytest.raises(CapabilityRejected, match="unknown capabilities"):
        registry.register(metadata, object(), ExtensionHealth(HealthState.HEALTHY))
    with pytest.raises(CapabilityRejected, match="unknown capability"):
        registry.require("third-party", "agent.execute-shell")


def test_provider_registration_does_not_change_deterministic_router() -> None:
    registry = ExtensionRegistry()
    router = DeterministicRouter()
    registry.register(
        ExtensionMetadata(
            "router:deterministic",
            ExtensionKind.ROUTE_ENGINE,
            frozenset({Capability.ROUTE_DETERMINISTIC}),
        ),
        router,
        ExtensionHealth(HealthState.HEALTHY),
    )

    before = router.route(
        "今天奶量",
        actor="caregiver",
        occurred_at=datetime.now(UTC),
        message_id="before",
    )
    registry.register(
        ExtensionMetadata(
            "agent:new-provider",
            ExtensionKind.AGENT_PROVIDER,
            frozenset({Capability.AGENT_ASK}),
        ),
        StubAgentProvider(),
        ExtensionHealth(HealthState.DEGRADED),
    )
    after = router.route(
        "今天奶量",
        actor="caregiver",
        occurred_at=datetime.now(UTC),
        message_id="after",
    )

    assert before.kind is after.kind is RouteKind.QUERY
    assert before.action == after.action == "today_feedings"


def test_extension_status_exposes_capabilities_and_health(tmp_path: Path) -> None:
    database_path = tmp_path / "bridge.db"
    app = create_app(
        Settings(
            database_url=f"sqlite:///{database_path}",
            agent_provider="hermes",
        )
    )
    create_schema(app.state.sessions)

    with TestClient(app) as client:
        response = client.get("/api/extensions/status")

    assert response.status_code == 200
    extensions = response.json()["extensions"]
    assert {item["kind"] for item in extensions} == {
        "message-channel",
        "route-engine",
        "baby-data",
        "agent-provider",
    }
    agent = next(item for item in extensions if item["kind"] == "agent-provider")
    assert agent["name"] == "agent:hermes"
    assert agent["health"] == "offline"


@pytest.mark.anyio
@pytest.mark.parametrize("provider", ["antigravity", "openclaw", "hermes"])
async def test_optional_agent_provider_http_contract(provider: str) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/ask"
        assert request.headers["Authorization"] == "Bearer secret"
        assert json.loads(request.content)["request_id"] == "contract-1"
        return httpx.Response(200, json={"answer": f"{provider}:ok"})

    gateway = HttpAgentGateway(
        "http://agent.test",
        "secret",
        1,
        CircuitBreaker(),
        provider,
        transport=httpx.MockTransport(handler),
    )
    try:
        answer = await gateway.ask("question", "context", request_id="contract-1")
    finally:
        await gateway.aclose()

    assert answer == f"{provider}:ok"
