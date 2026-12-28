"""Local pilot job state. API and broker serialize transitions in SQLite."""
import time

from sqlalchemy import select

from .config import DATA
from .db import Assignment, Project, Task, transaction, uid
from .services import emit, fail

ACTIVE = {"queued", "running", "stopping", "stop_unconfirmed"}
HEARTBEAT = DATA / "codex-broker.ready"


def save(db, project, job, body):
    project.spec = {**project.spec, "coding_pilot": job}
    emit(db, project, "coding." + job["state"], "builds",
         {"body": body, "job_id": job["id"], "role": "backend_lead"}, job["assignment_id"])


def queue(db, project):
    if project.status != "delivered" or project.lab:
        fail(409, "pilot_project", "Open a delivered expense project to run its backend coding pilot.")
    if project.spec.get("coding_pilot", {}).get("state") in ACTIVE:
        fail(409, "pilot_active", "A coding attempt is already active.")
    try:
        ready = time.time() - HEARTBEAT.stat().st_mtime < 15
    except FileNotFoundError:
        ready = False
    if not ready:
        fail(503, "pilot_offline", "Start Docker Desktop and the AgentHive coding broker first.")
    lead = db.scalar(select(Assignment).join(Task, Task.id == Assignment.task_id).where(
        Assignment.project_id == project.id, Task.role == "backend_lead", Assignment.status == "completed"
    ).order_by(Assignment.attempt.desc()).limit(1))
    if not lead:
        fail(409, "pilot_lead", "A verified backend lead is required.")
    job = dict(id=uid(), state="queued", assignment_id=lead.id)
    save(db, project, job, "Queued the backend lead's Python health endpoint assignment.")
    return job


def stop(db, project, job_id):
    job = project.spec.get("coding_pilot", {})
    if job.get("id") != job_id:
        fail(409, "pilot_stale", "This coding attempt has changed.")
    if job["state"] in ACTIVE:
        state = "stopped" if job["state"] == "queued" else "stopping"
        save(db, project, {**job, "state": state}, "Cancelled queued work." if state=="stopped" else "Revoked the attempt. Waiting for sandbox cleanup.")
    return project.spec["coding_pilot"]


def transition(project_id, job_id, expected, state, body, **values):
    with transaction(write=True) as db:
        project = db.get(Project, project_id)
        job = project.spec.get("coding_pilot", {}) if project else {}
        if job.get("id") != job_id or job.get("state") not in expected:
            return False
        save(db, project, {**job, **values, "state": state}, body)
        return True
