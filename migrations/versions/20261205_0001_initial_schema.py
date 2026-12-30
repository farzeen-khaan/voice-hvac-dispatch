"""initial schema

Revision ID: 466e35477227
Revises:
Create Date: 2026-12-05 15:32:00.463300

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "466e35477227"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "customers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("first_name", sa.String(length=50), nullable=False),
        sa.Column("last_name", sa.String(length=50), nullable=False),
        sa.Column("phone", sa.String(length=10), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("street", sa.String(length=200), nullable=False),
        sa.Column("unit", sa.String(length=50), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("state", sa.String(length=2), nullable=False),
        sa.Column("zip_code", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customers")),
    )
    op.create_index(
        "uq_customers_active_phone",
        "customers",
        ["phone"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_table(
        "service_jobs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("customer_id", sa.String(length=36), nullable=False),
        sa.Column(
            "equipment_type",
            sa.Enum(
                "furnace",
                "boiler",
                "heat_pump",
                "central_ac",
                "mini_split",
                "thermostat",
                "ductwork",
                "other",
                "unknown",
                name="equipment_type",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "issue_category",
            sa.Enum(
                "gas_smell",
                "co_alarm",
                "burning_smell",
                "no_heat",
                "no_cooling",
                "water_leak",
                "strange_noise",
                "thermostat_issue",
                "maintenance",
                "install_quote",
                "other",
                name="issue_category",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("indoor_temp_f", sa.Integer(), nullable=True),
        sa.Column("vulnerable_occupants", sa.Boolean(), nullable=False),
        sa.Column(
            "urgency",
            sa.Enum(
                "emergency",
                "urgent",
                "routine",
                name="urgency",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("triage_reasons", sa.JSON(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "new",
                "scheduled",
                "dispatched",
                "completed",
                "cancelled",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("window_date", sa.Date(), nullable=True),
        sa.Column("window_start", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(window_date IS NULL) = (window_start IS NULL)",
            name=op.f("ck_service_jobs_window_complete"),
        ),
        sa.CheckConstraint(
            "indoor_temp_f IS NULL OR indoor_temp_f BETWEEN 0 AND 130",
            name=op.f("ck_service_jobs_indoor_temp"),
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customers.id"], name=op.f("fk_service_jobs_customer_id_customers")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_service_jobs")),
    )
    op.create_index(
        op.f("ix_service_jobs_customer_id"), "service_jobs", ["customer_id"], unique=False
    )
    op.create_index(op.f("ix_service_jobs_status"), "service_jobs", ["status"], unique=False)
    op.create_index(op.f("ix_service_jobs_urgency"), "service_jobs", ["urgency"], unique=False)
    op.create_index(
        "ix_service_jobs_window", "service_jobs", ["window_date", "window_start"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_service_jobs_window", table_name="service_jobs")
    op.drop_index(op.f("ix_service_jobs_urgency"), table_name="service_jobs")
    op.drop_index(op.f("ix_service_jobs_status"), table_name="service_jobs")
    op.drop_index(op.f("ix_service_jobs_customer_id"), table_name="service_jobs")
    op.drop_table("service_jobs")
    op.drop_index(
        "uq_customers_active_phone",
        table_name="customers",
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.drop_table("customers")
