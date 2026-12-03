import base64
import hashlib
import hmac
import os
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from homelab_common.errors import ApplicationError
from weixin_ha_bridge.adapters.database import (
    AgentRequestRow,
    AuditEventRow,
    IdempotencyKeyRow,
    MessageEventRow,
    WeChatUserRow,
)
from weixin_ha_bridge.application.templates import render_template
from weixin_ha_bridge.domain.models import AuthenticatedUser, UserRole
from weixin_ha_bridge.domain.ports import WeChatAdapter

SENSITIVE_KEYS = frozenset({"authorization", "access_token", "context_token", "cookie", "token"})


def token_hash(token: str) -> str:
    """Hash an API token with a per-token salt; never persist the raw token."""
    salt = os.urandom(16)
    digest = hashlib.scrypt(token.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return "scrypt$" + base64.urlsafe_b64encode(salt + digest).decode("ascii")


def token_matches(stored: str, candidate: str) -> bool:
    if not stored.startswith("scrypt$"):
        # Existing Phase-1 records are deliberately denied until rotated.
        return False
    try:
        packed = base64.urlsafe_b64decode(stored.removeprefix("scrypt$").encode("ascii"))
        salt, expected = packed[:16], packed[16:]
    except (ValueError, TypeError):
        return False
    actual = hashlib.scrypt(candidate.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return hmac.compare_digest(expected, actual)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if key.lower() in SENSITIVE_KEYS else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


class NotificationService:
    def __init__(self, sessions: sessionmaker[Session], adapter: WeChatAdapter) -> None:
        self.sessions = sessions
        self.adapter = adapter

    def authenticate(self, raw_token: str) -> AuthenticatedUser:
        with self.sessions() as session:
            users = session.scalars(
                select(WeChatUserRow).where(WeChatUserRow.is_allowed.is_(True))
            ).all()
        for user in users:
            if user.api_token_hash is not None and token_matches(user.api_token_hash, raw_token):
                return AuthenticatedUser(wechat_id=user.wechat_id, role=UserRole(user.role))
        raise ApplicationError("unauthorized", "authentication failed", 401)

    async def notify(
        self,
        actor: AuthenticatedUser,
        recipient: str,
        template: str,
        data: dict[str, str],
        request_id: str,
    ) -> bool:
        if actor.role not in {UserRole.ADMIN, UserRole.CAREGIVER}:
            raise ApplicationError("forbidden", "insufficient role", 403)
        try:
            rendered = render_template(template, data)
        except ValueError as exc:
            raise ApplicationError(
                "invalid_template", "unknown notification template", 422
            ) from exc

        duplicate = False
        try:
            with self.sessions.begin() as session:
                key = session.get(IdempotencyKeyRow, request_id)
                if key is None:
                    session.add(IdempotencyKeyRow(request_id=request_id, operation="notify"))
                    session.add(
                        MessageEventRow(
                            request_id=request_id,
                            recipient=recipient,
                            template=template,
                            rendered_text=rendered,
                            delivery_status="pending",
                            attempts=0,
                        )
                    )
                    session.add(
                        AuditEventRow(
                            request_id=request_id,
                            actor_id=actor.wechat_id,
                            action="notify_queued",
                            details=redact(
                                {"recipient": recipient, "template": template, "data": data}
                            ),
                        )
                    )
                elif key.operation != "notify":
                    raise ApplicationError(
                        "idempotency_conflict", "request_id is already in use", 409
                    )
                else:
                    event = session.scalar(
                        select(MessageEventRow).where(MessageEventRow.request_id == request_id)
                    )
                    if event is not None and event.delivery_status == "sent":
                        return True
                    duplicate = True
        except IntegrityError as exc:
            raise ApplicationError(
                "idempotency_error", "could not reserve request id", 409
            ) from exc

        try:
            await self.adapter.send_text(recipient, rendered, request_id=request_id)
        except Exception as exc:
            with self.sessions.begin() as session:
                event = session.scalar(
                    select(MessageEventRow).where(MessageEventRow.request_id == request_id)
                )
                if event is not None:
                    event.attempts += 1
                    event.delivery_status = "pending"
                    event.last_error = type(exc).__name__
                session.add(
                    AuditEventRow(
                        request_id=request_id,
                        actor_id=actor.wechat_id,
                        action="notify_failed",
                        details={"error": type(exc).__name__},
                    )
                )
            raise ApplicationError(
                "wechat_unavailable", "notification delivery failed", 503
            ) from exc

        with self.sessions.begin() as session:
            event = session.scalar(
                select(MessageEventRow).where(MessageEventRow.request_id == request_id)
            )
            if event is not None:
                event.attempts += 1
                event.delivery_status = "sent"
                event.last_error = None
        return duplicate

    def record_agent_forward(
        self, actor: AuthenticatedUser, request_id: str, context_summary: str
    ) -> None:
        """Persist a minimal audit trail; never store the complete health conversation."""
        with self.sessions.begin() as session:
            session.add(
                AgentRequestRow(
                    request_id=request_id,
                    requester_id=actor.wechat_id,
                    status="queued",
                    context_summary="[minimal context supplied]",
                )
            )
            session.add(
                AuditEventRow(
                    request_id=request_id,
                    actor_id=actor.wechat_id,
                    action="agent_forwarded",
                    details={"context_summary": "[not persisted]"},
                )
            )

    def record_write_audit(
        self,
        actor: AuthenticatedUser,
        request_id: str,
        record_type: str,
        outcome: str,
        *,
        error: str | None = None,
    ) -> None:
        """Audit record attempts without persisting health values or message text."""
        details = {"record_type": record_type, "outcome": outcome}
        if error is not None:
            details["error"] = error
        with self.sessions.begin() as session:
            session.add(
                AuditEventRow(
                    request_id=request_id,
                    actor_id=actor.wechat_id,
                    action="record_write",
                    details=details,
                )
            )
