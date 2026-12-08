"""Persist confirmed deliveries on the Bot node."""

from alembic import op
import sqlalchemy as sa

revision = "0002_download_usage"
down_revision = "0001_chat_settings"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "download_usage",
        sa.Column("task_id", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("delivered_at", sa.BigInteger(), nullable=False),
        sa.Column("files", sa.Integer(), nullable=False),
        sa.Column("bytes", sa.BigInteger(), nullable=False),
        sa.Column("cached", sa.Boolean(), nullable=False),
        sa.CheckConstraint("files > 0 AND bytes >= 0 AND user_id > 0", name="ck_usage_values"),
    )
    op.create_index("ix_usage_user_time", "download_usage", ["user_id", "delivered_at"])


def downgrade():
    op.drop_table("download_usage")
