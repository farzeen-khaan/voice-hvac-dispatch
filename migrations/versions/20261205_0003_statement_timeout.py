"""Cap statement time for the app's database role

A phone caller is waiting on every query. A statement that runs past the limit is
cancelled, and the voice webhook turns that into a spoken fallback instead of
hanging until the platform abandons the tool call.

Set on the role rather than per connection or transaction: no extra round trip per
query, and it applies through transaction-mode poolers (e.g. Neon's pooled endpoint),
which don't accept per-connection startup options. Takes effect for new sessions.

Revision ID: 0003_statement_timeout
Revises: b76d461b3345
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_statement_timeout"
down_revision: str | None = "b76d461b3345"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATEMENT_TIMEOUT = "3s"


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"ALTER ROLE CURRENT_USER SET statement_timeout = '{STATEMENT_TIMEOUT}'")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER ROLE CURRENT_USER RESET statement_timeout")
