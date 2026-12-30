"""tool call idempotency

Revision ID: b76d461b3345
Revises: 466e35477227
Create Date: 2026-12-05 15:32:59.156206

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b76d461b3345"
down_revision: str | Sequence[str] | None = "466e35477227"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "tool_calls",
        sa.Column("tool_call_id", sa.String(length=100), nullable=False),
        sa.Column("tool", sa.String(length=50), nullable=False),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tool_call_id", name=op.f("pk_tool_calls")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("tool_calls")
