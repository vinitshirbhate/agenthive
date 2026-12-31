"""Persist approved local build runs."""
from alembic import op

from backend.db import BuildRun

revision = "003"
down_revision = "002"


def upgrade():
    bind = op.get_bind()
    BuildRun.__table__.create(bind)
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE public.build_runs ENABLE ROW LEVEL SECURITY")


def downgrade():
    BuildRun.__table__.drop(op.get_bind())
