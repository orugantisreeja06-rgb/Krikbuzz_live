"""Persist AI-selected highlights for completed innings.

Revision ID: 0002_innings_summaries
Revises: 0001_initial
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_innings_summaries"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "innings_summaries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "match_id",
            sa.String(length=64),
            sa.ForeignKey("matches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("innings", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default="generating",
            nullable=False,
        ),
        sa.Column("highlights", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "innings > 0", name="ck_innings_summaries_innings_positive"
        ),
        sa.CheckConstraint(
            "status IN ('generating', 'available', 'unavailable', 'error')",
            name="ck_innings_summaries_status",
        ),
        sa.UniqueConstraint(
            "match_id", "innings", name="uq_innings_summaries_match_innings"
        ),
    )
    op.create_index(
        "ix_innings_summaries_match_id", "innings_summaries", ["match_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_innings_summaries_match_id", table_name="innings_summaries")
    op.drop_table("innings_summaries")
