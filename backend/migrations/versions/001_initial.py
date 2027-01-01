"""Initial AgentHive schema."""
from alembic import op

from backend.db import Base

revision = "001"
down_revision = None


def upgrade():
    bind = op.get_bind()
    tables = [table for table in Base.metadata.sorted_tables
              if table.name not in {"build_runs", "swarm_runs", "preview_runs", "web_revisions"}]
    Base.metadata.create_all(bind, tables=tables)
    op.execute("CREATE UNIQUE INDEX active_agent_version ON agent_versions (agent_id) WHERE active")
    op.execute("CREATE UNIQUE INDEX live_task_assignment ON assignments (task_id) "
               "WHERE status IN ('invited','accepted','running','submitted')")
    if bind.dialect.name == "postgresql":
        for table in tables:
            op.execute(f"ALTER TABLE {table.name} ENABLE ROW LEVEL SECURITY")
        if bind.exec_driver_sql("SELECT to_regnamespace('auth') IS NOT NULL").scalar():
            op.execute("CREATE POLICY read_own_projects ON projects FOR SELECT TO authenticated "
                       "USING (owner_id = (SELECT auth.uid()))")
            op.execute("CREATE POLICY read_own_events ON events FOR SELECT TO authenticated USING "
                       "(EXISTS (SELECT 1 FROM projects WHERE id = events.project_id AND owner_id = (SELECT auth.uid())))")
            op.execute("GRANT SELECT ON projects, events TO authenticated")
            op.execute("ALTER PUBLICATION supabase_realtime ADD TABLE events")


def downgrade():
    Base.metadata.drop_all(op.get_bind(), tables=[
        table for table in Base.metadata.sorted_tables
        if table.name not in {"build_runs", "swarm_runs", "preview_runs", "web_revisions"}
    ])
