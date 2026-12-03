import logging

from agent_runner.logging import JsonRedactingFormatter as AgentFormatter
from weixin_ha_bridge.logging import JsonRedactingFormatter as BridgeFormatter


def _record() -> logging.LogRecord:
    return logging.LogRecord(
        "quality-gate",
        logging.INFO,
        __file__,
        1,
        "payload=%s",
        (
            {
                "Authorization": "Bearer authorization-secret",
                "context_token": "context-secret",
                "Cookie": "cookie-secret",
                "question": "宝宝今天原始健康对话",
            },
        ),
        None,
    )


def test_bridge_json_logging_redacts_credentials_and_family_input() -> None:
    rendered = BridgeFormatter().format(_record())
    for secret in (
        "authorization-secret",
        "context-secret",
        "cookie-secret",
        "宝宝今天原始健康对话",
    ):
        assert secret not in rendered
    assert "[REDACTED]" in rendered


def test_bridge_logging_redacts_telegram_token_in_url() -> None:
    record = logging.LogRecord(
        "quality-gate",
        logging.ERROR,
        __file__,
        1,
        "failed url=https://api.telegram.org/bot123456:never-leak-this/getUpdates",
        (),
        None,
    )
    rendered = BridgeFormatter().format(record)
    assert "never-leak-this" not in rendered
    assert "bot[REDACTED]" in rendered


def test_agent_json_logging_redacts_credentials_and_family_input() -> None:
    rendered = AgentFormatter().format(_record())
    for secret in (
        "authorization-secret",
        "context-secret",
        "cookie-secret",
        "宝宝今天原始健康对话",
    ):
        assert secret not in rendered
    assert "[REDACTED]" in rendered
