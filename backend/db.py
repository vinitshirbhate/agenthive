from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy import create_engine, event, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .config import DATA, DATABASE_URL


def uid():
    return str(uuid4())


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSON().with_variant(JSONB(), "postgresql")}
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=uid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Agent(Base):
    __tablename__ = "agents"
    owner_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    display_name: Mapped[str]
    public_key: Mapped[str] = mapped_column(unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=True)


class Version(Base):
    __tablename__ = "agent_versions"
    __table_args__ = (UniqueConstraint("agent_id", "version"),)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), index=True)
    version: Mapped[str]
    manifest: Mapped[dict]
    benchmark: Mapped[dict]
    instruction_digest: Mapped[str]
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Project(Base):
    __tablename__ = "projects"
    owner_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    brief: Mapped[str]
    spec: Mapped[dict] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(default="draft")
    revision: Mapped[int] = mapped_column(default=0)
    next_seq: Mapped[int] = mapped_column(default=0)
    accepted_commit: Mapped[str | None]
    mode: Mapped[str]
    lab: Mapped[bool] = mapped_column(default=False)


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (UniqueConstraint("project_id", "role"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    role: Mapped[str]
    requirements: Mapped[dict]


class Decision(Base):
    __tablename__ = "decisions"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    requester_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id"))
    winner_id: Mapped[str | None] = mapped_column(ForeignKey("agent_versions.id"))
    snapshot: Mapped[dict]


class Assignment(Base):
    __tablename__ = "assignments"
    __table_args__ = (UniqueConstraint("task_id", "attempt"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    version_id: Mapped[str] = mapped_column(ForeignKey("agent_versions.id"), index=True)
    decision_id: Mapped[str] = mapped_column(ForeignKey("decisions.id"))
    attempt: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(default="running")
    runtime_ref: Mapped[str] = mapped_column(default=uid)
    lease_hash: Mapped[str]
    expires_at: Mapped[int]


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (UniqueConstraint("project_id", "seq"), UniqueConstraint("project_id", "source_id"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    seq: Mapped[int]
    source_id: Mapped[str]
    kind: Mapped[str]
    channel: Mapped[str]
    assignment_id: Mapped[str | None] = mapped_column(ForeignKey("assignments.id"))
    payload: Mapped[dict]


class Artifact(Base):
    __tablename__ = "artifacts"
    __table_args__ = (UniqueConstraint("assignment_id", "kind", "revision"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id"))
    revision: Mapped[int]
    kind: Mapped[str]
    digest: Mapped[str]
    base_digest: Mapped[str | None]
    private_path: Mapped[str]


class Verification(Base):
    __tablename__ = "verifications"
    __table_args__ = (UniqueConstraint("artifact_id", "revision_digest", "suite_version"),
                      CheckConstraint("quality >= 0 AND quality <= 1"))
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"))
    revision_digest: Mapped[str]
    suite_version: Mapped[str]
    status: Mapped[str]
    quality: Mapped[float]
    evidence: Mapped[dict]


class Incident(Base):
    __tablename__ = "incidents"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), unique=True)
    scenario: Mapped[str]
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id"))
    claimed_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id"))
    evidence: Mapped[dict]
    result: Mapped[str]
    attributed: Mapped[bool]


class ReputationEvent(Base):
    __tablename__ = "reputation_events"
    __table_args__ = (
        UniqueConstraint("project_id", "version_id", "role"), UniqueConstraint("incident_id", "version_id"),
        CheckConstraint("(verification_id IS NULL) <> (incident_id IS NULL)"),
        CheckConstraint("quality IS NULL OR (quality >= 0 AND quality <= 1)"),
        CheckConstraint("penalty >= 0"),
    )
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    version_id: Mapped[str] = mapped_column(ForeignKey("agent_versions.id"), index=True)
    role: Mapped[str | None]
    verification_id: Mapped[str | None] = mapped_column(ForeignKey("verifications.id"))
    incident_id: Mapped[str | None] = mapped_column(ForeignKey("incidents.id"))
    quality: Mapped[float | None]
    penalty: Mapped[float]
    reason: Mapped[str]


class Nonce(Base):
    __tablename__ = "request_nonces"
    __table_args__ = (UniqueConstraint("agent_id", "nonce"),)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"))
    nonce: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[int]


class Command(Base):
    __tablename__ = "commands"
    __table_args__ = (UniqueConstraint("owner_id", "action", "key"),)
    owner_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    action: Mapped[str]
    key: Mapped[str]
    payload_digest: Mapped[str]
    result: Mapped[dict]


class BuildRun(Base):
    __tablename__ = "build_runs"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    revision: Mapped[int]
    status: Mapped[str] = mapped_column(String(24))
    stage: Mapped[str | None] = mapped_column(String(24))
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    message: Mapped[str | None]
    source_digest: Mapped[str | None] = mapped_column(String(64))
    profile_digest: Mapped[str] = mapped_column(String(64))
    verification: Mapped[dict | None]


class SwarmRun(Base):
    __tablename__ = "swarm_runs"
    id: Mapped[str] = mapped_column(ForeignKey("build_runs.id"), primary_key=True)
    tasks: Mapped[dict]


class PreviewRun(Base):
    __tablename__ = "preview_runs"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    digest: Mapped[str] = mapped_column(String(64))
    profile_digest: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    expires_at: Mapped[int]
    ticket_hash: Mapped[str | None] = mapped_column(String(64))
    ticket_expires_at: Mapped[int | None]
    session_hash: Mapped[str | None] = mapped_column(String(64))
    message: Mapped[str | None]


class WebRevision(Base):
    __tablename__ = "web_revisions"
    __table_args__ = (UniqueConstraint("project_id", "digest"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    digest: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict]


engine = create_engine(DATABASE_URL, pool_pre_ping=True)
if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def sqlite_settings(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")


@contextmanager
def transaction(write=False):
    with Session(engine, expire_on_commit=False) as db:
        with db.begin():
            if write and engine.dialect.name == "sqlite":
                db.execute(text("BEGIN IMMEDIATE"))
            yield db
