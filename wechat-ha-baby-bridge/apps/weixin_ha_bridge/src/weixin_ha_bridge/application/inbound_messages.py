"""Application orchestration for inbound private WeChat text.

This is intentionally the only place which composes routing, Baby Buddy and the
optional Agent gateway.  The domain router remains deterministic and network-free.
"""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from weixin_ha_bridge.adapters.database import WeChatUserRow
from weixin_ha_bridge.application.agent_client import AgentUnavailable
from weixin_ha_bridge.application.baby_buddy_write import BabyBuddyWriteService
from weixin_ha_bridge.application.family_context import FamilyContextBuilder
from weixin_ha_bridge.application.notifications import NotificationService
from weixin_ha_bridge.application.wechat_binding import WeChatBindingService
from weixin_ha_bridge.domain.baby_buddy import (
    ConfirmationRequired,
    DiaperRecord,
    FeedingRecord,
    SleepEnd,
    SleepStart,
    TemperatureRecord,
)
from weixin_ha_bridge.domain.extensions import (
    AgentProvider,
    BabyDataProvider,
    MessageChannelAdapter,
    RouteEngine,
)
from weixin_ha_bridge.domain.models import AuthenticatedUser, UserRole
from weixin_ha_bridge.domain.routing import RouteDecision, RouteKind
from weixin_ha_bridge.domain.wechat import InboundTextMessage

_AGENT_DOWNGRADE = "复杂问答服务暂不可用，请稍后重试。"


class InboundMessageService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        adapter: MessageChannelAdapter,
        binding: WeChatBindingService,
        router: RouteEngine,
        reader: BabyDataProvider,
        writer: BabyBuddyWriteService,
        agent: AgentProvider,
        notifications: NotificationService,
        writes_enabled: bool = True,
        timezone: str = "Asia/Shanghai",
        feeding_interval_minutes: int = 180,
    ) -> None:
        self.sessions = sessions
        self.adapter = adapter
        self.binding = binding
        self.router = router
        self.reader = reader
        self.writer = writer
        self.agent = agent
        self.notifications = notifications
        self.writes_enabled = writes_enabled
        self.timezone = ZoneInfo(timezone)
        self.feeding_interval = timedelta(minutes=feeding_interval_minutes)
        self.context_builder = FamilyContextBuilder(reader)

    def _actor(self, sender_id: str) -> AuthenticatedUser | None:
        with self.sessions() as session:
            row = session.scalar(
                select(WeChatUserRow).where(
                    WeChatUserRow.wechat_id == sender_id, WeChatUserRow.is_allowed.is_(True)
                )
            )
        return AuthenticatedUser(row.wechat_id, UserRole(row.role)) if row is not None else None

    async def handle(self, message: InboundTextMessage) -> None:
        if message.text.strip() == "绑定":
            outcome = self.binding.bind(message.sender_id, message.text)
            if outcome.accepted:
                await self.adapter.send_text(
                    message.sender_id, "绑定成功。", request_id=message.message_id
                )
            return
        actor = self._actor(message.sender_id)
        if actor is None:
            # Do not disclose account existence or allowlist membership.
            await self.adapter.send_text(
                message.sender_id, "此账号未获授权。", request_id=message.message_id
            )
            return
        decision = self.router.route(
            message.text,
            actor=actor.wechat_id,
            occurred_at=datetime.now(UTC),
            message_id=message.message_id,
        )
        if decision.kind is RouteKind.DUPLICATE:
            return
        if decision.kind is RouteKind.QUERY:
            reply = await self._query(decision, message.message_id)
        elif decision.kind is RouteKind.RECORD:
            reply = await self._record(decision, actor, message.message_id)
        elif decision.kind is RouteKind.COMPLEX:
            reply = await self._complex(message.text, actor, message.message_id)
        else:
            reply = decision.reply
        await self.adapter.send_text(message.sender_id, reply, request_id=message.message_id)

    async def _query(self, decision: RouteDecision, request_id: str) -> str:
        if decision.action == "help":
            return (
                "可用查询：\n"
                "/状态 — 今日概览\n/奶量 — 今日奶量\n/上次 — 上次吃奶\n"
                "上次睡觉 — 最近一次睡眠\n还有多久吃奶 — 按喂奶间隔估算\n"
                "/睡眠 — 今日睡眠\n/尿片 — 今日尿片\n/帮助 — 指令说明"
            )
        if decision.action == "today_status":
            feeding = await self.reader.today_feedings(request_id=request_id)
            sleep = await self.reader.today_sleep(request_id=request_id)
            diapers = await self.reader.today_diapers(request_id=request_id)
            activity = await self.reader.current_activity(request_id=request_id)
            sleeping = "；正在睡觉" if activity is not None and activity.name == "sleep" else ""
            return (
                f"今日概览：奶量 {feeding.total_amount_ml or 0:g}mL（{feeding.count}次）；"
                f"睡眠约 {(sleep.total_duration_seconds or 0) // 60}分钟（{sleep.count}次）；"
                f"尿片 {diapers.count}次{sleeping}。"
            )
        if decision.action == "today_feedings":
            feeding_summary = await self.reader.today_feedings(request_id=request_id)
            amount = feeding_summary.total_amount_ml or 0
            return f"今天奶量：{amount:g}mL（{feeding_summary.count}次）。"
        if decision.action == "latest_feeding":
            latest_feeding = await self.reader.latest_feeding(request_id=request_id)
            return (
                "暂无喂奶记录。"
                if latest_feeding is None
                else self._event_reply(
                    "上次吃奶",
                    latest_feeding,
                    f"{latest_feeding.get('amount', '未知')}mL",
                )
            )
        if decision.action == "latest_sleep":
            activity = await self.reader.current_activity(request_id=request_id)
            if activity is not None and activity.name == "sleep":
                return f"宝宝正在睡觉，从 {self._format_time(activity.started_at)} 开始。"
            latest_sleep = await self.reader.latest_sleep(request_id=request_id)
            return (
                "暂无睡眠记录。"
                if latest_sleep is None
                else self._event_reply(
                    "上次睡觉",
                    latest_sleep,
                    self._duration_text(latest_sleep.get("duration")),
                )
            )
        if decision.action == "next_feeding":
            latest_feeding = await self.reader.latest_feeding(request_id=request_id)
            feeding_end = latest_feeding.get("end") if latest_feeding is not None else None
            if not isinstance(feeding_end, str):
                return "暂无喂奶记录，无法估算下一次吃奶时间。"
            next_at = self._parse_time(feeding_end) + self.feeding_interval
            remaining = next_at - datetime.now(UTC)
            if remaining.total_seconds() <= 0:
                return f"已经到预计吃奶时间（{self._format_time(next_at)}）。"
            minutes = max(1, round(remaining.total_seconds() / 60))
            return f"预计 {self._format_time(next_at)} 吃奶，约还有 {minutes} 分钟。"
        if decision.action == "current_sleep":
            activity = await self.reader.current_activity(request_id=request_id)
            if activity is not None and activity.name == "sleep":
                return "宝宝正在睡觉。"
            return "当前未在睡眠计时。"
        if decision.action == "today_sleep":
            sleep_summary = await self.reader.today_sleep(request_id=request_id)
            minutes = (sleep_summary.total_duration_seconds or 0) // 60
            return f"今天睡了约{minutes}分钟（{sleep_summary.count}次）。"
        diaper_summary = await self.reader.today_diapers(request_id=request_id)
        return f"今天尿片：{diaper_summary.count}次。"

    async def _record(
        self, decision: RouteDecision, actor: AuthenticatedUser, request_id: str
    ) -> str:
        if not self.writes_enabled:
            return "当前为通知优先模式；Telegram 仅提供查询，记录请在 Baby Buddy 中完成。"
        if actor.role is UserRole.VIEWER:
            self.notifications.record_write_audit(
                actor, request_id, decision.action or "unknown", "forbidden"
            )
            return "此账号为只读角色，不能写入记录。"
        now = datetime.now(UTC)
        key = f"wechat:{request_id}"
        try:
            if decision.action == "feeding":
                amount = float(decision.payload["amount_ml"])
                result = await self.writer.feeding(
                    FeedingRecord(
                        started_at=now, ended_at=now, amount_ml=amount, idempotency_key=key
                    ),
                    request_id=request_id,
                )
                detail = f"奶量 {amount:g}mL"
            elif decision.action == "diaper":
                wet, solid = bool(decision.payload["wet"]), bool(decision.payload["solid"])
                result = await self.writer.diaper(
                    DiaperRecord(occurred_at=now, wet=wet, solid=solid, idempotency_key=key),
                    request_id=request_id,
                )
                detail = "湿尿片" if wet else "便便"
            elif decision.action == "sleep_start":
                activity = await self.reader.current_activity(request_id=request_id)
                if activity is not None and activity.name == "sleep":
                    return "当前已有睡眠计时，未重复开始。"
                result = await self.writer.sleep_start(
                    SleepStart(started_at=now, idempotency_key=key), request_id=request_id
                )
                detail = "开始睡眠"
            elif decision.action == "sleep_end":
                activity = await self.reader.current_activity(request_id=request_id)
                if activity is None or activity.name != "sleep":
                    return "当前没有正在进行的睡眠计时。"
                result = await self.writer.sleep_end(
                    SleepEnd(timer_id=activity.timer_id, idempotency_key=key),
                    request_id=request_id,
                )
                detail = "结束睡眠"
            elif decision.action == "temperature":
                value = float(decision.payload["temperature_c"])
                result = await self.writer.temperature(
                    TemperatureRecord(occurred_at=now, temperature_c=value, idempotency_key=key),
                    request_id=request_id,
                )
                detail = f"体温 {value:g}°C"
            else:
                return "该记录类型尚未支持。"
        except ConfirmationRequired:
            self.notifications.record_write_audit(
                actor, request_id, decision.action or "unknown", "confirmation_required"
            )
            return "该数值或时间超出常规范围，请确认后由管理员记录。"
        except Exception as exc:
            self.notifications.record_write_audit(
                actor,
                request_id,
                decision.action or "unknown",
                "failed",
                error=type(exc).__name__,
            )
            return "记录失败，请稍后重试。"
        if result is None:
            self.notifications.record_write_audit(
                actor, request_id, decision.action or "unknown", "duplicate"
            )
            return "重复请求已忽略，未重复记录。"
        self.notifications.record_write_audit(
            actor, request_id, decision.action or "unknown", "succeeded"
        )
        return (
            f"已记录：{detail}；时间 {now.isoformat(timespec='minutes')}；"
            f"记录人 {actor.wechat_id}。"
        )

    def _format_time(self, value: datetime) -> str:
        local = value.astimezone(self.timezone)
        return local.strftime("%m月%d日 %H:%M")

    @staticmethod
    def _parse_time(value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))

    @staticmethod
    def _duration_text(value: object) -> str:
        if not isinstance(value, str):
            return "时长未知"
        return f"持续 {value}"

    def _event_reply(self, label: str, row: dict[str, object], detail: str) -> str:
        value = row.get("end") or row.get("start") or row.get("time")
        if not isinstance(value, str):
            return f"{label}：{detail}。"
        return f"{label}：{self._format_time(self._parse_time(value))}，{detail}。"

    async def _complex(self, question: str, actor: AuthenticatedUser, request_id: str) -> str:
        # The first integration passes no raw history.  The Agent receives only a
        # small aggregate assembled by Bridge, never credentials or private IDs.
        context = await self.context_builder.build(question, request_id=request_id)
        self.notifications.record_agent_forward(actor, request_id, context)
        try:
            return await self.agent.ask(question, context, request_id=request_id)
        except AgentUnavailable:
            return _AGENT_DOWNGRADE
