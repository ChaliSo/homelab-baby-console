from datetime import UTC, datetime

import pytest

from weixin_ha_bridge.domain.router_config import RouterPayload
from weixin_ha_bridge.domain.routing import DeterministicRouter, RouteKind

NOW = datetime(2026, 7, 26, 10, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    "text,action",
    [
        ("今天奶量", "today_feedings"),
        ("上次吃奶", "latest_feeding"),
        ("宝宝睡了吗", "current_sleep"),
        ("今天睡了多久", "today_sleep"),
        ("今天几次尿片", "today_diapers"),
    ],
)
def test_queries(text: str, action: str) -> None:
    assert (
        DeterministicRouter().route(text, actor="妈妈", occurred_at=NOW, message_id=text).action
        == action
    )


@pytest.mark.parametrize(
    "text,action",
    [
        ("/奶量", "today_feedings"),
        ("/上次", "latest_feeding"),
        ("/睡眠", "today_sleep"),
        ("/尿片", "today_diapers"),
        ("/状态", "today_status"),
        ("/帮助", "help"),
    ],
)
def test_telegram_query_aliases(text: str, action: str) -> None:
    decision = DeterministicRouter().route(
        text, actor="admin", occurred_at=NOW, message_id=f"query:{action}"
    )

    assert decision.kind is RouteKind.QUERY
    assert decision.action == action


@pytest.mark.parametrize(
    "text,action,value",
    [
        ("奶150", "feeding", 150),
        ("奶 一百五十 毫升", "feeding", 150),
        ("奶150ml", "feeding", 150),
        ("体温37.5", "temperature", 37.5),
        ("体温三十七点五℃", "temperature", 37.5),
    ],
)
def test_numeric_writes(text: str, action: str, value: float) -> None:
    decision = DeterministicRouter().route(text, actor="妈妈", occurred_at=NOW, message_id=text)
    assert decision.kind is RouteKind.RECORD and decision.action == action
    assert (
        value in decision.payload.values()
        and "记录人 妈妈" in decision.reply
        and "时间" in decision.reply
    )


@pytest.mark.parametrize(
    "text,action",
    [("湿片", "diaper"), ("湿尿片", "diaper"), ("便便", "diaper"), ("睡了", "sleep_start")],
)
def test_fixed_writes_and_whitespace(text: str, action: str) -> None:
    decision = DeterministicRouter().route(
        f"  {text}  ", actor="爸爸", occurred_at=NOW, message_id=text
    )
    assert decision.kind is RouteKind.RECORD and decision.action == action


@pytest.mark.parametrize(
    "text", ["奶", "体温", "醒了", "奶-1", "体温50", "删除今天记录", "批量修改尿片", "奶量是多少"]
)
def test_clarification_or_rejection(text: str) -> None:
    decision = DeterministicRouter().route(text, actor="妈妈", occurred_at=NOW, message_id=text)
    assert decision.kind in {RouteKind.CLARIFICATION, RouteKind.REJECTED}


def test_duplicate_and_complex_question() -> None:
    router = DeterministicRouter()
    assert (
        router.route("奶150", actor="妈妈", occurred_at=NOW, message_id="same").kind
        is RouteKind.RECORD
    )
    assert (
        router.route("奶150", actor="妈妈", occurred_at=NOW, message_id="same").kind
        is RouteKind.DUPLICATE
    )
    assert (
        router.route("宝宝为什么不睡？", actor="妈妈", occurred_at=NOW, message_id="q").kind
        is RouteKind.COMPLEX
    )
    assert (
        router.route("西瓜可以吃吗？", actor="妈妈", occurred_at=NOW, message_id="food-q").kind
        is RouteKind.COMPLEX
    )


def test_published_route_config_controls_execution_target() -> None:
    config = RouterPayload.model_validate(
        {
            "schema_version": 1,
            "routes": [
                {
                    "name": "custom-last-sleep",
                    "match_type": "exact",
                    "pattern": "睡眠记录",
                    "target": "latest_sleep",
                    "priority": 100,
                    "enabled": True,
                }
            ],
            "channels": [],
            "agents": [],
        }
    )
    router = DeterministicRouter(config)

    decision = router.route("睡眠记录", actor="妈妈", occurred_at=NOW, message_id="custom")

    assert decision.kind is RouteKind.QUERY
    assert decision.action == "latest_sleep"


def test_published_route_config_disables_unlisted_legacy_fallback() -> None:
    config = RouterPayload.model_validate(
        {
            "schema_version": 1,
            "routes": [
                {
                    "name": "only-help",
                    "match_type": "exact",
                    "pattern": "/帮助",
                    "target": "help",
                    "priority": 100,
                    "enabled": True,
                }
            ],
            "channels": [],
            "agents": [],
        }
    )
    router = DeterministicRouter(config)

    decision = router.route("奶150", actor="妈妈", occurred_at=NOW, message_id="disabled")

    assert decision.kind is RouteKind.CLARIFICATION
    assert decision.action == "unknown"


def test_published_query_prefix_wins_over_question_fallback() -> None:
    config = RouterPayload.model_validate(
        {
            "schema_version": 1,
            "routes": [
                {
                    "name": "next-feeding",
                    "match_type": "prefix",
                    "pattern": "还有多久吃奶",
                    "target": "next_feeding",
                    "priority": 100,
                    "enabled": True,
                },
                {
                    "name": "question-fallback",
                    "match_type": "contains",
                    "pattern": "？",
                    "target": "agent_question",
                    "priority": 10,
                    "enabled": True,
                },
            ],
            "channels": [],
            "agents": [],
        }
    )
    decision = DeterministicRouter(config).route(
        "还有多久吃奶？", actor="妈妈", occurred_at=NOW, message_id="next-feeding"
    )

    assert decision.kind is RouteKind.QUERY
    assert decision.action == "next_feeding"
