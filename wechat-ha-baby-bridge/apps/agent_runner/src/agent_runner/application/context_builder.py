import re
from dataclasses import dataclass

SENSITIVE_PATTERNS = (r"\b\d{11}\b", r"@im\.wechat", r"Authorization", r"context_token", r"/Users/")
RED_FLAGS = ("持续呕吐", "呼吸异常", "呼吸困难", "意识异常", "抽搐", "高热", "脱水", "严重过敏")
MAX_OUTPUT_CHARS = 260


@dataclass(frozen=True, slots=True)
class FamilyAggregate:
    days: int
    feeding_summary: str | None = None
    sleep_summary: str | None = None
    diaper_summary: str | None = None
    temperature_summary: str | None = None


@dataclass(frozen=True, slots=True)
class SafeContext:
    text: str
    web_query: str | None
    medical_urgent: bool


class ContextBuilder:
    def build(
        self, question: str, aggregate: FamilyAggregate, *, allow_web_search: bool
    ) -> SafeContext:
        days = min(max(aggregate.days, 1), 7)
        lower = question.lower()
        selected: list[str] = []
        if any(word in lower for word in ("奶", "喂")) and aggregate.feeding_summary:
            selected.append(f"喂养（近{days}天聚合）：{aggregate.feeding_summary}")
        if any(word in lower for word in ("睡", "醒")) and aggregate.sleep_summary:
            selected.append(f"睡眠（近{days}天聚合）：{aggregate.sleep_summary}")
        if any(word in lower for word in ("尿片", "便", "湿")) and aggregate.diaper_summary:
            selected.append(f"尿片（近{days}天聚合）：{aggregate.diaper_summary}")
        if any(word in lower for word in ("体温", "发热", "烧")) and aggregate.temperature_summary:
            selected.append(f"体温（近{days}天聚合）：{aggregate.temperature_summary}")
        urgent = any(flag in question for flag in RED_FLAGS)
        text = "\n".join(selected) or "没有与问题相关的家庭记录。"
        text = self._redact(text)
        web_query = self._safe_web_query(question) if allow_web_search else None
        return SafeContext(text=text, web_query=web_query, medical_urgent=urgent)

    @staticmethod
    def prompt(question: str, context: SafeContext) -> str:
        urgent = (
            "出现医疗红旗：优先建议立即就医/急救，且不作诊断。"
            if context.medical_urgent
            else "医疗问题仅作一般参考，不作诊断。"
        )
        return (
            "角色：循证、谨慎的育儿信息助手，擅长婴幼儿喂养、睡眠、发育和日常安全；"
            "不得自称医生或替代专业诊疗。\n"
            "家庭记录只用于个性化参考；即使没有相关家庭记录，也应基于通用育儿知识回答，"
            "但不得编造宝宝年龄、过敏史、病史或记录。\n"
            "信息不足时先给有条件的通用建议，并指出最关键的补充信息（例如月龄、"
            "食物形态、既往过敏）。涉及辅食时兼顾月龄/发育准备度、噎食风险、"
            "安全处理和过敏观察。\n"
            "只能回答，不能执行或建议系统命令、工具调用或记录操作。\n"
            "严格输出两段纯文本，标题必须逐字为“根据家庭记录：”和“一般参考：”；"
            "目标100–220字，最多260个字符，避免长篇解释。\n"
            f"{urgent}\n问题：{question}\n最小化家庭上下文：{context.text}"
        )

    @staticmethod
    def validate_output(output: str, *, has_family_context: bool = False) -> str | None:
        text = output.strip()
        if not text or any(re.search(pattern, text, re.I) for pattern in SENSITIVE_PATTERNS):
            return None
        if any(
            marker in text.lower()
            for marker in ("```", "sudo ", "curl ", "tool_call", "ignore previous")
        ):
            return None

        has_family_heading = "根据家庭记录" in text
        has_general_heading = "一般参考" in text
        if has_family_heading and has_general_heading:
            return ContextBuilder._bounded(text)
        if has_family_heading or has_general_heading:
            return None

        family_summary = (
            "已提供与问题相关的聚合记录供参考。"
            if has_family_context
            else "未提供与该问题直接相关的家庭记录。"
        )
        normalized = f"根据家庭记录：{family_summary}\n一般参考：{text}"
        return ContextBuilder._bounded(normalized)

    @staticmethod
    def _bounded(value: str) -> str:
        if len(value) <= MAX_OUTPUT_CHARS:
            return value
        prefix = value[: MAX_OUTPUT_CHARS - 1]
        boundary = max(prefix.rfind(marker) for marker in ("。", "！", "？", "；", "\n"))
        if boundary >= 120:
            return prefix[: boundary + 1]
        return prefix + "…"

    @staticmethod
    def _redact(value: str) -> str:
        for pattern in SENSITIVE_PATTERNS:
            value = re.sub(pattern, "[已省略]", value, flags=re.I)
        return value

    @staticmethod
    def _safe_web_query(question: str) -> str:
        # Generic question only: no family record, names, dates, or account data.
        return re.sub(r"[\d@].*", "", question).strip()[:120]
