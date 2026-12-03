from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from weixin_ha_bridge.domain.router_config import PublishedRouterConfig


class Base(DeclarativeBase):
    pass


class WeChatUserRow(Base):
    __tablename__ = "wechat_users"
    wechat_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    api_token_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_allowed: Mapped[bool] = mapped_column(nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class WeChatSessionRow(Base):
    __tablename__ = "wechat_sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    wechat_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    session_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MessageEventRow(Base):
    __tablename__ = "message_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    recipient: Mapped[str] = mapped_column(String(128), nullable=False)
    template: Mapped[str] = mapped_column(String(64), nullable=False)
    rendered_text: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class IdempotencyKeyRow(Base):
    __tablename__ = "idempotency_keys"
    request_id: Mapped[str] = mapped_column(String(256), primary_key=True)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class AuditEventRow(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class AgentRequestRow(Base):
    __tablename__ = "agent_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    requester_id: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    context_summary: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class RouterConfigCacheRow(Base):
    __tablename__ = "router_config_cache"
    key: Mapped[str] = mapped_column(String(32), primary_key=True, default="published")
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    published_at: Mapped[str] = mapped_column(String(64), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


def load_router_config_cache(
    factory: sessionmaker[Session],
) -> PublishedRouterConfig | None:
    with factory() as session:
        row = session.get(RouterConfigCacheRow, "published")
        if row is None:
            return None
        return PublishedRouterConfig.model_validate(
            {
                "revision": row.revision,
                "checksum": row.checksum,
                "schema_version": row.schema_version,
                "payload": row.payload,
                "published_at": row.published_at,
            }
        )


def save_router_config_cache(factory: sessionmaker[Session], config: PublishedRouterConfig) -> None:
    with factory.begin() as session:
        row = session.get(RouterConfigCacheRow, "published")
        values = {
            "revision": config.revision,
            "checksum": config.checksum,
            "schema_version": config.schema_version,
            "payload": config.payload.model_dump(),
            "published_at": config.published_at,
        }
        if row is None:
            session.add(RouterConfigCacheRow(key="published", **values))
        else:
            for key, value in values.items():
                setattr(row, key, value)


def make_session_factory(database_url: str) -> sessionmaker[Session]:
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return sessionmaker(
        create_engine(database_url, connect_args=connect_args), expire_on_commit=False
    )


def create_schema(factory: sessionmaker[Session]) -> None:
    """Test-only schema helper.

    Production deployments must run Alembic before starting the application; keeping
    this explicit helper avoids silently deriving a production schema from ORM code.
    """
    Base.metadata.create_all(factory.kw["bind"])
