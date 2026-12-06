"""m3 fact review decisions (ADR 0029)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-06 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fact_marks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("workspace_id", sa.String(length=64), nullable=False),
        sa.Column("fact_id", sa.String(length=40), nullable=False),
        sa.Column("mark", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("principal", sa.String(length=200), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("fact_marks", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_fact_marks_workspace_id"), ["workspace_id"])
        batch_op.create_index(batch_op.f("ix_fact_marks_fact_id"), ["fact_id"])


def downgrade() -> None:
    with op.batch_alter_table("fact_marks", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_fact_marks_fact_id"))
        batch_op.drop_index(batch_op.f("ix_fact_marks_workspace_id"))
    op.drop_table("fact_marks")
