"""Read-only readiness checks for the live web-app profile."""

import argparse
import json
import os
from importlib.metadata import version
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ("DATABASE_URL", "SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "UPSTASH_BOX_API_KEY",
           "UPSTASH_CODEX_RUNNER_ID")
FRONTEND = ("NEXT_PUBLIC_API_BASE_URL", "NEXT_PUBLIC_SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY")


def database_status(value):
    if not value:
        return "missing", "untested", "untested"
    try:
        if value.startswith(("postgres://", "postgresql://")):
            value = "postgresql+psycopg://" + value.split("://", 1)[1]
        url = make_url(value)
        if url.get_backend_name() != "postgresql":
            return "failed", "untested", "untested"
        engine = create_engine(url, connect_args={"connect_timeout": 5}, hide_parameters=True)
        try:
            with engine.connect() as connection:
                tables = set(inspect(connection).get_table_names())
                heads = set(connection.scalars(text("SELECT version_num FROM alembic_version"))) if "alembic_version" in tables else set()
                from alembic.config import Config
                from alembic.script import ScriptDirectory

                config = Config()
                config.set_main_option("script_location", (ROOT / "backend" / "migrations").as_posix())
                current = heads == set(ScriptDirectory.from_config(config).get_heads())
                seeded = "agent_versions" in tables and connection.scalar(
                    text("SELECT EXISTS (SELECT 1 FROM agent_versions WHERE active)")
                )
                return "ready", "ready" if current else "failed", "ready" if seeded else "failed"
        finally:
            engine.dispose()
    except (SQLAlchemyError, ValueError, ImportError):
        return "failed", "untested", "untested"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("full", "supabase"), default="full")
    args = parser.parse_args()
    backend = {**dotenv_values(ROOT / ".env"), **os.environ}
    frontend = {**dotenv_values(ROOT / "frontend" / ".env.local"), **os.environ}
    backend_names = BACKEND if args.profile == "full" else BACKEND[:3]
    settings = {
        name: "ready" if values.get(name) else "missing"
        for values, names in ((backend, backend_names), (frontend, FRONTEND))
        for name in names
    }
    same_project = all(
        backend.get(name) and backend[name].rstrip("/") == (frontend.get("NEXT_PUBLIC_" + name) or "").rstrip("/")
        for name in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY")
    )
    db, migrations, registry = database_status(backend.get("DATABASE_URL"))
    checks = {"supabase_settings_match": "ready" if same_project else "failed",
              "database": db, "migrations": migrations, "registry": registry}
    if args.profile == "full":
        checks.update(upstash_live="untested", codex_live="untested")
    print(json.dumps({"settings": settings, "checks": checks, "upstash_box_sdk": version("upstash-box")}, indent=2))
    return 0 if all(state == "ready" for state in settings.values()) and same_project and db == migrations == registry == "ready" else 1


if __name__ == "__main__":
    raise SystemExit(main())
