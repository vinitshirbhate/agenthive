"""Track local preview sessions and accepted web revisions."""
from alembic import op

from backend.db import PreviewRun, WebRevision

revision = "006"
down_revision = "005"


def upgrade():
    bind = op.get_bind()
    for model in (PreviewRun, WebRevision):
        model.__table__.create(bind)
        if bind.dialect.name == "postgresql":
            op.execute(f"ALTER TABLE public.{model.__tablename__} ENABLE ROW LEVEL SECURITY")


def downgrade():
    bind = op.get_bind()
    for model in (WebRevision, PreviewRun):
        model.__table__.drop(bind)
