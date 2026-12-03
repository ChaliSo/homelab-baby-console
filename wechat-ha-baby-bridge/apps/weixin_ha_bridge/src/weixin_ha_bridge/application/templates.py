from typing import Final

TEMPLATES: Final[dict[str, str]] = {
    "feeding_started": "喂奶已开始。",
    "feeding_completed": "喂奶已完成。",
    "sleep_started": "宝宝已开始睡觉。",
    "sleep_completed": "宝宝已醒来。",
    "diaper_logged": "换尿布已记录。",
    "write_failed": "记录失败，请稍后重试。",
    "record_feeding": "🍼 新喂奶记录：{amount}mL；{time}",
    "record_diaper": "🧷 新尿片记录：{detail}；{time}",
    "record_sleep": "😴 新睡眠记录：{duration}分钟；{time}",
    "record_temperature": "🌡️ 新体温记录：{temperature}°C；{time}",
}


def render_template(template: str, data: dict[str, str]) -> str:
    """Render only registered fixed templates; data is deliberately not free text."""
    try:
        base = TEMPLATES[template]
    except KeyError as exc:
        raise ValueError("unknown notification template") from exc
    try:
        return base.format_map(data)
    except KeyError as exc:
        raise ValueError("notification template data is incomplete") from exc
