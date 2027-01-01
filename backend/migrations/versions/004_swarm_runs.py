"""Store the general build task graph, assignments, and handoffs."""
from alembic import op

from backend.db import SwarmRun

revision = "004"
down_revision = "003"


def upgrade():
    bind = op.get_bind()
    SwarmRun.__table__.create(bind)
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE public.swarm_runs ENABLE ROW LEVEL SECURITY")


def downgrade():
    SwarmRun.__table__.drop(op.get_bind())
