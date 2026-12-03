import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from weixin_ha_bridge.domain.router_config import RouterPayload


class RouteKind(StrEnum):
    QUERY = "query"
    RECORD = "record"
    CLARIFICATION = "clarification"
    COMPLEX = "complex"
    REJECTED = "rejected"
    DUPLICATE = "duplicate"


@dataclass(frozen=True, slots=True)
class RouteDecision:
    kind: RouteKind
    action: str
    payload: dict[str, str | int | float | bool]
    reply: str
    missing_fields: tuple[str, ...] = ()


_DELETE_WORDS = ("删除", "删掉", "覆盖", "修改全部", "批量", "清空")
_QUERIES = {
    "今天奶量": "today_feedings",
    "/奶量": "today_feedings",
    "/milk": "today_feedings",
    "上次吃奶": "latest_feeding",
    "/上次": "latest_feeding",
    "/last": "latest_feeding",
    "宝宝睡了吗": "current_sleep",
    "今天睡了多久": "today_sleep",
    "/睡眠": "today_sleep",
    "/sleep": "today_sleep",
    "今天几次尿片": "today_diapers",
    "/尿片": "today_diapers",
    "/diapers": "today_diapers",
    "/状态": "today_status",
    "/status": "today_status",
    "/帮助": "help",
    "/help": "help",
}
_CN_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def _cn_int(value: str) -> float | None:
    if value.isdigit():
        return float(value)
    if "点" in value:
        left, right = value.split("点", 1)
        whole = _cn_int(left)
        if whole is None or not right or any(char not in _CN_DIGITS for char in right):
            return None
        return float(f"{int(whole)}.{''.join(str(_CN_DIGITS[char]) for char in right)}")
    total = current = 0
    units = {"十": 10, "百": 100, "千": 1000}
    for char in value:
        if char in _CN_DIGITS:
            current = _CN_DIGITS[char]
        elif char in units:
            total += (current or 1) * units[char]
            current = 0
        else:
            return None
    return float(total + current) if total + current else None


def _number(text: str) -> float | None:
    matched = re.search(r"-?\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千点]+", text)
    if matched is None:
        return None
    value = matched.group()
    return float(value) if re.fullmatch(r"-?\d+(?:\.\d+)?", value) else _cn_int(value)


class DeterministicRouter:
    """Pure deterministic parser. It returns decisions and never calls clients or an LLM."""

    def __init__(
        self,
        config: RouterPayload | None = None,
        config_provider: Callable[[], RouterPayload | None] | None = None,
    ) -> None:
        self._seen_message_ids: set[str] = set()
        self._config = config
        self._config_provider = config_provider

    def set_config(self, config: RouterPayload | None) -> None:
        """Replace the active rules after startup without replacing the router."""
        self._config = config

    def _active_config(self) -> RouterPayload | None:
        return self._config_provider() if self._config_provider else self._config

    @staticmethod
    def _configured_match(config: RouterPayload, compact: str) -> tuple[str, str] | None:
        routes = sorted(config.routes, key=lambda item: (-item.priority, item.name))
        for route in routes:
            if not route.enabled:
                continue
            pattern = re.sub(r"\s+", "", route.pattern).casefold()
            matched = (
                compact == pattern
                if route.match_type == "exact"
                else compact.startswith(pattern)
                if route.match_type == "prefix"
                else pattern in compact
            )
            if matched:
                return route.target, pattern
        return None

    def _configured_decision(
        self,
        target: str,
        pattern: str,
        compact: str,
        *,
        actor: str,
        timestamp: str,
    ) -> RouteDecision:
        if target in {
            "today_feedings",
            "latest_feeding",
            "latest_sleep",
            "next_feeding",
            "current_sleep",
            "today_sleep",
            "today_diapers",
            "today_status",
            "help",
        }:
            return RouteDecision(RouteKind.QUERY, target, {}, "正在查询。")
        if target == "agent_question":
            return RouteDecision(
                RouteKind.COMPLEX, "agent_question", {}, "这是复杂问题，将转交受限问答服务。"
            )
        if target == "record_feeding":
            return self._feeding_decision(compact, timestamp, actor)
        if target == "record_temperature":
            return self._temperature_decision(compact, timestamp, actor)
        if target == "record_diaper":
            if any(word in compact for word in ("大小便", "混合", "湿便")):
                wet, solid, detail = True, True, "大小便"
            elif any(word in compact for word in ("便便", "大便", "排便", "固体")):
                wet, solid, detail = False, True, "便便"
            else:
                wet, solid, detail = True, False, "湿尿片"
            return self._record("diaper", {"wet": wet, "solid": solid}, detail, timestamp, actor)
        if target == "start_sleep":
            return self._record("sleep_start", {}, "开始睡眠", timestamp, actor)
        if target == "end_sleep":
            return RouteDecision(RouteKind.RECORD, "sleep_end", {}, "正在结束当前睡眠。")
        del pattern
        return RouteDecision(
            RouteKind.CLARIFICATION,
            "unknown",
            {},
            "这条规则的处理方式暂未接通，请联系管理员。",
            ("intent",),
        )

    def _feeding_decision(self, compact: str, timestamp: str, actor: str) -> RouteDecision:
        amount = _number(compact)
        if amount is None:
            return RouteDecision(
                RouteKind.CLARIFICATION,
                "feeding",
                {},
                "请提供奶量，例如：奶150。",
                ("amount_ml",),
            )
        if not 0 < amount <= 2000:
            return RouteDecision(
                RouteKind.CLARIFICATION,
                "feeding",
                {"amount_ml": amount},
                "奶量超出可记录范围，请确认。",
                ("confirmation",),
            )
        return self._record(
            "feeding", {"amount_ml": amount}, f"奶量 {amount:g}mL", timestamp, actor
        )

    def _temperature_decision(self, compact: str, timestamp: str, actor: str) -> RouteDecision:
        value = _number(compact)
        if value is None:
            return RouteDecision(
                RouteKind.CLARIFICATION,
                "temperature",
                {},
                "请提供体温，例如：体温37.5。",
                ("temperature_c",),
            )
        if not 25 <= value <= 45:
            return RouteDecision(
                RouteKind.CLARIFICATION,
                "temperature",
                {"temperature_c": value},
                "体温超出可记录范围，请确认。",
                ("confirmation",),
            )
        return self._record(
            "temperature", {"temperature_c": value}, f"体温 {value:g}°C", timestamp, actor
        )

    def route(
        self, text: str, *, actor: str, occurred_at: datetime, message_id: str
    ) -> RouteDecision:
        if message_id in self._seen_message_ids:
            return RouteDecision(RouteKind.DUPLICATE, "ignore", {}, "重复消息已忽略。")
        self._seen_message_ids.add(message_id)
        compact = re.sub(r"\s+", "", text)
        if any(word in compact for word in _DELETE_WORDS):
            return RouteDecision(
                RouteKind.REJECTED, "reject_mutation", {}, "不支持删除、覆盖或批量修改记录。"
            )
        timestamp = occurred_at.isoformat(timespec="minutes")
        config = self._active_config()
        if config is not None:
            match = self._configured_match(config, compact.casefold())
            if match is None:
                return RouteDecision(
                    RouteKind.CLARIFICATION,
                    "unknown",
                    {},
                    "未识别指令。发送 /帮助 查看可用查询。",
                    ("intent",),
                )
            target, pattern = match
            return self._configured_decision(
                target,
                pattern,
                compact.casefold(),
                actor=actor,
                timestamp=timestamp,
            )
        if compact in _QUERIES:
            return RouteDecision(RouteKind.QUERY, _QUERIES[compact], {}, "正在查询。")
        if compact in {"湿片", "湿尿片", "尿湿了"}:
            return self._record("diaper", {"wet": True, "solid": False}, "湿尿片", timestamp, actor)
        if compact in {"便便", "大便", "便便了"}:
            return self._record("diaper", {"wet": False, "solid": True}, "便便", timestamp, actor)
        if compact == "睡了":
            return self._record("sleep_start", {}, "开始睡眠", timestamp, actor)
        if compact == "醒了":
            return RouteDecision(
                RouteKind.CLARIFICATION,
                "sleep_end",
                {},
                "需要当前睡眠计时器，无法直接结束睡眠。",
                ("timer_id",),
            )
        if compact.startswith("奶"):
            return self._feeding_decision(compact, timestamp, actor)
        if compact.startswith("体温"):
            return self._temperature_decision(compact, timestamp, actor)
        if (
            compact.endswith("?")
            or compact.endswith("？")
            or any(word in compact for word in ("为什么", "怎么办", "建议", "原因"))
        ):
            return RouteDecision(
                RouteKind.COMPLEX, "agent_question", {}, "这是复杂问题，将转交受限问答服务。"
            )
        return RouteDecision(
            RouteKind.CLARIFICATION,
            "unknown",
            {},
            "未识别指令。发送 /帮助 查看可用查询。",
            ("intent",),
        )

    @staticmethod
    def _record(
        action: str,
        payload: dict[str, str | int | float | bool],
        detail: str,
        timestamp: str,
        actor: str,
    ) -> RouteDecision:
        # This is a proposed record, not a success acknowledgement.
        return RouteDecision(
            RouteKind.RECORD,
            action,
            payload,
            f"准备记录：{detail}；时间 {timestamp}；记录人 {actor}。",
        )
