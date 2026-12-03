from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select

from weixin_ha_bridge.adapters.baby_buddy import FakeBabyBuddyClient
from weixin_ha_bridge.adapters.database import AuditEventRow, WeChatUserRow, create_schema
from weixin_ha_bridge.adapters.fake_wechat import FakeWeChatAdapter
from weixin_ha_bridge.config import Settings
from weixin_ha_bridge.domain.baby_buddy import Activity, Summary
from weixin_ha_bridge.domain.routing import RouteDecision, RouteKind
from weixin_ha_bridge.domain.wechat import InboundTextMessage
from weixin_ha_bridge.main import create_app


@pytest.mark.anyio
async def test_allowlisted_user_must_bind_then_write_before_success_reply(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path}/bridge.db",
            allowed_wechat_user_ids=frozenset({"mom@im.wechat"}),
        )
    )
    create_schema(app.state.notification_service.sessions)
    service = app.state.inbound_message_service
    adapter = app.state.wechat_adapter
    assert isinstance(adapter, FakeWeChatAdapter)

    await service.handle(InboundTextMessage("bind-1", "mom@im.wechat", "绑定", "context"))
    await service.handle(InboundTextMessage("milk-1", "mom@im.wechat", "奶150", "context"))

    assert app.state.baby_buddy_client.calls[0][0] == "feeding"
    assert adapter.sent[0][1] == "绑定成功。"
    assert "已记录：奶量 150mL" in adapter.sent[1][1]

    await service.handle(InboundTextMessage("milk-2", "mom@im.wechat", "奶600", "context"))
    assert "请确认" in adapter.sent[2][1]
    assert len(app.state.baby_buddy_client.calls) == 1
    with app.state.sessions() as session:
        audits = session.scalars(
            select(AuditEventRow).where(AuditEventRow.action == "record_write")
        ).all()
        assert [(event.details["record_type"], event.details["outcome"]) for event in audits] == [
            ("feeding", "succeeded"),
            ("feeding", "confirmation_required"),
        ]


@pytest.mark.anyio
async def test_viewer_cannot_write_and_has_no_baby_buddy_side_effect(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path}/bridge.db",
            allowed_message_user_ids=frozenset({"viewer"}),
            allowed_message_user_roles={"viewer": "viewer"},
        )
    )
    create_schema(app.state.sessions)
    await app.state.inbound_message_service.handle(
        InboundTextMessage("bind-viewer", "viewer", "绑定", "fake")
    )
    await app.state.inbound_message_service.handle(
        InboundTextMessage("write-viewer", "viewer", "奶150", "fake")
    )

    assert app.state.baby_buddy_client.calls == []
    assert "只读角色" in app.state.wechat_adapter.sent[-1][1]
    with app.state.sessions() as session:
        user = session.get(WeChatUserRow, "viewer")
        audit = session.scalars(
            select(AuditEventRow).where(AuditEventRow.request_id == "write-viewer")
        ).one()
        assert user is not None and user.role == "viewer"
        assert audit.details == {"record_type": "feeding", "outcome": "forbidden"}


@pytest.mark.anyio
async def test_sleep_start_does_not_duplicate_existing_timer(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path}/bridge.db",
            allowed_wechat_user_ids=frozenset({"mom@im.wechat"}),
        )
    )
    create_schema(app.state.notification_service.sessions)
    await app.state.inbound_message_service.handle(
        InboundTextMessage("bind", "mom@im.wechat", "绑定", "context")
    )
    client = app.state.baby_buddy_client
    assert isinstance(client, FakeBabyBuddyClient)
    client.activity = Activity(timer_id=1, name="sleep", started_at=datetime.now(UTC))
    await app.state.inbound_message_service.handle(
        InboundTextMessage("sleep", "mom@im.wechat", "睡了", "context")
    )
    assert client.calls == []
    assert "未重复开始" in app.state.wechat_adapter.sent[-1][1]


@pytest.mark.anyio
async def test_unknown_sender_cannot_reach_baby_buddy_or_agent(tmp_path: Path) -> None:
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path}/bridge.db"))
    create_schema(app.state.notification_service.sessions)
    await app.state.inbound_message_service.handle(
        InboundTextMessage("unknown-1", "unknown@im.wechat", "为什么哭？", "context")
    )
    assert app.state.baby_buddy_client.calls == []
    assert app.state.wechat_adapter.sent == [("unknown@im.wechat", "此账号未获授权。", "unknown-1")]


@pytest.mark.anyio
async def test_offline_agent_does_not_block_simple_query_or_record(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path}/bridge.db",
            allowed_message_user_ids=frozenset({"mom"}),
            agent_provider="openclaw",
        )
    )
    create_schema(app.state.notification_service.sessions)
    service = app.state.inbound_message_service

    await service.handle(InboundTextMessage("bind", "mom", "绑定", "fake"))
    await service.handle(InboundTextMessage("query", "mom", "今天奶量", "fake"))
    await service.handle(InboundTextMessage("record", "mom", "奶120", "fake"))

    replies = [value[1] for value in app.state.wechat_adapter.sent]
    assert "今天奶量：0mL（0次）。" in replies
    assert any("已记录：奶量 120mL" in value for value in replies)
    agent_status = next(
        item for item in app.state.extension_registry.snapshot() if item["kind"] == "agent-provider"
    )
    assert agent_status["health"] == "offline"


@pytest.mark.anyio
async def test_query_replies_cover_latest_sleep_and_next_feeding(tmp_path: Path) -> None:
    class QueryClient(FakeBabyBuddyClient):
        async def today_feedings(self, *, request_id: str) -> Summary:
            del request_id
            return Summary(count=2, total_amount_ml=340)

        async def today_sleep(self, *, request_id: str) -> Summary:
            del request_id
            return Summary(count=1, total_duration_seconds=5400)

        async def today_diapers(self, *, request_id: str) -> Summary:
            del request_id
            return Summary(count=3)

        async def latest_feeding(self, *, request_id: str) -> dict[str, object]:
            del request_id
            return {
                "start": "2026-07-26T06:30:00+00:00",
                "end": "2026-07-26T06:30:00+00:00",
                "amount": 170,
            }

        async def latest_sleep(self, *, request_id: str) -> dict[str, object]:
            del request_id
            return {
                "start": "2026-07-26T03:00:00+00:00",
                "end": "2026-07-26T04:30:00+00:00",
                "duration": "01:30:00",
            }

    app = create_app(Settings(database_url=f"sqlite:///{tmp_path}/bridge.db"))
    query_client = QueryClient()
    app.state.baby_buddy_client = query_client
    app.state.inbound_message_service.reader = query_client
    service = app.state.inbound_message_service

    async def reply(action: str) -> str:
        return await service._query(
            RouteDecision(RouteKind.QUERY, action, {}, "正在查询。"), "query"
        )

    assert "340mL" in await reply("today_feedings")
    assert "上次吃奶" in await reply("latest_feeding")
    assert "上次睡觉" in await reply("latest_sleep")
    assert "预计" in await reply("next_feeding")
    assert "当前未在睡眠计时" in await reply("current_sleep")
    assert "90分钟" in await reply("today_sleep")
    assert "尿片：3次" in await reply("today_diapers")
    assert "/帮助" in await reply("help")


@pytest.mark.anyio
async def test_ha_write_success_triggers_fixed_notification_only_after_write(
    tmp_path: Path,
) -> None:
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path}/bridge.db",
            ha_webhook_token="ha-secret",  # type: ignore[arg-type]
            admin_wechat_user_id="admin@im.wechat",
        )
    )
    create_schema(app.state.notification_service.sessions)
    await app.state.ha_event_service.handle(
        "diaper_logged", {"wet": "true", "solid": "false"}, request_id="ha-event-1"
    )
    assert app.state.baby_buddy_client.calls[0][0] == "diaper"
    assert app.state.wechat_adapter.sent == [
        ("admin@im.wechat", "换尿布已记录。", "notify:ha-event-1")
    ]
    with app.state.sessions() as session:
        audit = session.scalars(
            select(AuditEventRow).where(
                AuditEventRow.request_id == "ha-event-1",
                AuditEventRow.action == "record_write",
            )
        ).one()
        assert audit.actor_id == "home-assistant"
        assert audit.details == {"record_type": "diaper", "outcome": "succeeded"}
