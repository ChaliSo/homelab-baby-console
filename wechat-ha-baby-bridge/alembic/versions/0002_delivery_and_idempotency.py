"""delivery retry state and durable Baby Buddy idempotency keys

Revision ID: 0002_delivery
Revises: 0001_phase1
Create Date: 2026-07-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_delivery"
down_revision = "0001_phase1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("message_events") as batch:
        batch.add_column(
            sa.Column("delivery_status", sa.String(16), nullable=False, server_default="pending")
        )
        batch.add_column(sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("last_error", sa.Text(), nullable=True))
    with op.batch_alter_table("idempotency_keys") as batch:
        batch.alter_column("request_id", existing_type=sa.String(128), type_=sa.String(256))


def downgrade() -> None:
    with op.batch_alter_table("idempotency_keys") as batch:
        batch.alter_column("request_id", existing_type=sa.String(256), type_=sa.String(128))
    with op.batch_alter_table("message_events") as batch:
        batch.drop_column("last_error")
        batch.drop_column("attempts")
        batch.drop_column("delivery_status")
