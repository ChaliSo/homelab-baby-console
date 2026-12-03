from pathlib import Path

import httpx
import pytest

from agent_runner.main import app as agent_app
from weixin_ha_bridge.adapters.database import create_schema
from weixin_ha_bridge.config import Settings
from weixin_ha_bridge.main import create_app


@pytest.mark.anyio
async def test_bridge_health_has_request_id(tmp_path: Path) -> None:
    bridge_app = create_app(Settings(database_url=f"sqlite:///{tmp_path}/bridge.db"))
    create_schema(bridge_app.state.sessions)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=bridge_app), base_url="http://test"
    ) as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "weixin-ha-bridge"}
    assert response.headers["X-Request-ID"]


@pytest.mark.anyio
async def test_bridge_ready_and_metrics(tmp_path: Path) -> None:
    bridge_app = create_app(Settings(database_url=f"sqlite:///{tmp_path}/bridge.db"))
    create_schema(bridge_app.state.sessions)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=bridge_app), base_url="http://test"
    ) as client:
        assert (await client.get("/ready")).status_code == 200
        metrics = await client.get("/metrics")
    assert "bridge_agent_circuit_open 0" in metrics.text


@pytest.mark.anyio
async def test_agent_health() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=agent_app), base_url="http://test"
    ) as client:
        response = await client.get("/health", headers={"X-Request-ID": "test-id"})
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "agent-runner"}
    assert response.headers["X-Request-ID"] == "test-id"
