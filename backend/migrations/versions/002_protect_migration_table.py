"""Keep Alembic's version table private to database administration."""

from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name != "postgresql":
        return

    op.execute("ALTER TABLE public.alembic_version ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.alembic_version FROM PUBLIC")
    # Plain PostgreSQL installations may have neither Supabase client role.
    for role in ("anon", "authenticated"):
        if connection.exec_driver_sql("SELECT to_regrole(%s) IS NOT NULL", (role,)).scalar_one():
            op.execute(f"REVOKE ALL PRIVILEGES ON TABLE public.alembic_version FROM {role}")


def downgrade():
    # Older application versions also use the table through the migration owner.
    # Keep the access restriction when rolling back an application deployment.
    pass
