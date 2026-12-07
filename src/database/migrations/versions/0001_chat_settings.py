"""Create per-chat settings for fresh installations."""

from alembic import op
import sqlalchemy as sa

revision = "0001_chat_settings"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "chat_settings",
        sa.Column("chat_id", sa.BigInteger(), primary_key=True),
        sa.Column("quality", sa.String(6), nullable=False, server_default="high"),
        sa.Column("format", sa.String(8), nullable=False, server_default="video"),
        sa.CheckConstraint("quality IN ('high', 'medium', 'low')", name="ck_chat_settings_quality"),
        sa.CheckConstraint("format IN ('video', 'audio', 'document')", name="ck_chat_settings_format"),
    )


def downgrade():
    op.drop_table("chat_settings")
