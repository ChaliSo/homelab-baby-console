"""last-known-good published router configuration

Revision ID: 0004_router_config_cache
Revises: 0003_nullable_api_token
Create Date: 2026-07-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_router_config_cache"
down_revision = "0003_nullable_api_token"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "router_config_cache",
        sa.Column("key", sa.String(32), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("published_at", sa.String(64), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("router_config_cache")
