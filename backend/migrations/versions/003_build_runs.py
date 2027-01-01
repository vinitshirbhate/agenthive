"""Persist approved local build runs."""
from alembic import op
import sqlalchemy as sa

revision = "003"
down_revision = "002"


def upgrade():
    bind = op.get_bind()
    op.create_table(
        "build_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("stage", sa.String(24)),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("message", sa.String()),
        sa.Column("source_digest", sa.String(64)),
        sa.Column("profile_digest", sa.String(64), nullable=False),
    )
    op.create_index("ix_build_runs_project_id", "build_runs", ["project_id"])
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE public.build_runs ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("build_runs")
