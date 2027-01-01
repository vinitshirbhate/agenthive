"""Persist functional test evidence for local build runs."""
from alembic import op
from sqlalchemy import JSON, Column
from sqlalchemy.dialects.postgresql import JSONB

revision = "005"
down_revision = "004"


def upgrade():
    op.add_column("build_runs", Column("verification", JSON().with_variant(JSONB(), "postgresql"), nullable=True))


def downgrade():
    op.drop_column("build_runs", "verification")
