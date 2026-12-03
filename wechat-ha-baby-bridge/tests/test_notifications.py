from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from weixin_ha_bridge.adapters.database import (
    AgentRequestRow,
    AuditEventRow,
    MessageEventRow,
    WeChatUserRow,
    create_schema,
)
from weixin_ha_bridge.application.notifications import token_hash
from weixin_ha_bridge.config import Settings
from weixin_ha_bridge.domain.models import AuthenticatedUser, UserRole
from weixin_ha_bridge.main import create_app


def make_client(tmp_path: Path) -> Any:
    settings = Settings(database_url=f"sqlite:///{tmp_path}/test.db", api_rate_limit_per_minute=2)
    app = create_app(settings)
    create_schema(app.state.notification_service.sessions)
    with app.state.notification_service.sessions.begin() as session:
        session.add(
            WeChatUserRow(
                wechat_id="caregiver-1",
                role="caregiver",
                api_token_hash=token_hash("test-token"),
                is_allowed=True,
            )
        )
        session.add(
            WeChatUserRow(
                wechat_id="viewer-1",
                role="viewer",
                api_token_hash=token_hash("viewer-token"),
                is_allowed=True,
            )
        )
    return app


@pytest.mark.anyio
async def test_notify_renders_template_audits_and_is_idempotent(tmp_path: Path) -> None:
    app = make_client(tmp_path)
    payload = {
        "recipient": "mom",
        "template": "feeding_started",
        "data": {"context_token": "secret"},
        "request_id": "req-1",
    }
    headers = {"Authorization": "Bearer test-token"}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = await client.post("/api/notify", json=payload, headers=headers)
        repeated = await client.post("/api/notify", json=payload, headers=headers)

    assert first.status_code == 200
    assert first.json() == {"request_id": "req-1", "duplicate": False, "status": "accepted"}
    assert repeated.json()["duplicate"] is True
    assert app.state.wechat_adapter.sent == [("mom", "喂奶已开始。", "req-1")]
    with app.state.notification_service.sessions() as session:
        assert len(session.scalars(select(MessageEventRow)).all()) == 1
        audit = session.scalars(select(AuditEventRow)).one()
        assert audit.details["data"]["context_token"] == "[REDACTED]"


@pytest.mark.anyio
async def test_notify_rejects_unknown_token_viewer_unknown_template_and_free_text(
    tmp_path: Path,
) -> None:
    app = make_client(tmp_path)
    valid = {"recipient": "mom", "template": "feeding_started", "data": {}, "request_id": "req-2"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.post("/api/notify", json=valid)).status_code == 401
        assert (
            await client.post(
                "/api/notify", json=valid, headers={"Authorization": "Bearer viewer-token"}
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/notify",
                json={**valid, "template": "anything"},
                headers={"Authorization": "Bearer test-token"},
            )
        ).status_code == 422
        assert (
            await client.post(
                "/api/notify",
                json={**valid, "text": "free form"},
                headers={"Authorization": "Bearer test-token"},
            )
        ).status_code == 422


@pytest.mark.anyio
async def test_rate_limit(tmp_path: Path) -> None:
    app = make_client(tmp_path)
    headers = {"Authorization": "Bearer test-token"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for request_id in ("req-3", "req-4"):
            response = await client.post(
                "/api/notify",
                json={
                    "recipient": "mom",
                    "template": "sleep_started",
                    "data": {},
                    "request_id": request_id,
                },
                headers=headers,
            )
            assert response.status_code == 200
        response = await client.post(
            "/api/notify",
            json={
                "recipient": "mom",
                "template": "sleep_started",
                "data": {},
                "request_id": "req-5",
            },
            headers=headers,
        )
        assert response.status_code == 429


def test_agent_forward_audits_only_a_bounded_context_summary(tmp_path: Path) -> None:
    app = make_client(tmp_path)
    service = app.state.notification_service
    service.record_agent_forward(
        AuthenticatedUser("caregiver-1", UserRole.CAREGIVER), "agent-1", "summary " * 200
    )
    with service.sessions() as session:
        request = session.scalars(select(AgentRequestRow)).one()
        audit = session.scalars(
            select(AuditEventRow).where(AuditEventRow.action == "agent_forwarded")
        ).one()
        assert request.context_summary == "[minimal context supplied]"
        assert audit.details["context_summary"] == "[not persisted]"
        assert audit.request_id == "agent-1"
