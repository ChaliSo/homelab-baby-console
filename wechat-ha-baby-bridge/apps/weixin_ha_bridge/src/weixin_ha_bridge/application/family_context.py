"""Minimum-data context construction owned by Bridge, not Agent Runner."""

from weixin_ha_bridge.domain.baby_buddy import BabyBuddyReadClient


class FamilyContextBuilder:
    """Select only question-relevant aggregates; no history or identity is included."""

    def __init__(self, reader: BabyBuddyReadClient) -> None:
        self.reader = reader

    async def build(self, question: str, *, request_id: str) -> str:
        selected: list[str] = []
        if any(word in question for word in ("奶", "喂")):
            summary = await self.reader.today_feedings(request_id=request_id)
            selected.append(f"今日喂养：{summary.count}次，合计{summary.total_amount_ml or 0:g}mL")
        if any(word in question for word in ("睡", "醒")):
            summary = await self.reader.today_sleep(request_id=request_id)
            minutes = (summary.total_duration_seconds or 0) // 60
            selected.append(f"今日睡眠：{summary.count}次，合计{minutes}分钟")
        if any(word in question for word in ("尿片", "便", "湿")):
            summary = await self.reader.today_diapers(request_id=request_id)
            selected.append(f"今日尿片：{summary.count}次")
        # Do not silently fetch full histories just to fill an Agent prompt.
        return "；".join(selected) if selected else "没有与问题相关的家庭记录。"
