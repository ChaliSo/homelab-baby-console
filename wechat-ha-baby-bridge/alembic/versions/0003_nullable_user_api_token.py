"""human binding users do not have synthetic API tokens

Revision ID: 0003_nullable_api_token
Revises: 0002_delivery
Create Date: 2026-07-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_nullable_api_token"
down_revision = "0002_delivery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("wechat_users") as batch:
        batch.alter_column("api_token_hash", existing_type=sa.String(128), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("wechat_users") as batch:
        batch.alter_column("api_token_hash", existing_type=sa.String(128), nullable=False)
