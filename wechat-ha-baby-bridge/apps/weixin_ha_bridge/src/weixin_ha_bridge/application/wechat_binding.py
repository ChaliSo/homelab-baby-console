from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from weixin_ha_bridge.adapters.database import WeChatUserRow
from weixin_ha_bridge.domain.models import UserRole
from weixin_ha_bridge.domain.wechat import BindingResult


class WeChatBindingService:
    """Only an allowlisted or QR-bootstrap-authorized user may bind."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        allowlist: frozenset[str],
        roles: dict[str, UserRole] | None = None,
    ) -> None:
        self.sessions = sessions
        self.allowlist = allowlist
        self.roles = roles or {}

    def bind(self, sender_id: str, text: str) -> BindingResult:
        if text.strip() != "绑定":
            return BindingResult(False, "binding_phrase_required")
        role = self.roles.get(sender_id, UserRole.CAREGIVER)
        with self.sessions.begin() as session:
            existing = session.scalar(
                select(WeChatUserRow).where(WeChatUserRow.wechat_id == sender_id)
            )
            allowed_by_qr_setup = existing is not None and existing.is_allowed
            if sender_id not in self.allowlist and not allowed_by_qr_setup:
                return BindingResult(False, "sender_not_allowlisted")
            if existing is not None:
                existing.is_allowed = True
                if sender_id in self.allowlist:
                    existing.role = role.value
            else:
                session.add(
                    WeChatUserRow(
                        wechat_id=sender_id,
                        role=role.value,
                        api_token_hash=None,
                        is_allowed=True,
                    )
                )
        return BindingResult(True, f"bound_as_{role.value}")
