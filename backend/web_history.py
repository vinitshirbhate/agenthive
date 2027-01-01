"""Immutable source history for the local general builder."""

from sqlalchemy import select

from .db import WebRevision


def remember_revision(db, project, *, restored_from=None):
    source = project.spec.get("source_draft") or {}
    plan = project.spec.get("web_plan")
    if not plan or not source.get("startup_checked"):
        return
    exists = db.scalar(select(WebRevision.id).where(WebRevision.project_id == project.id,
                                                    WebRevision.digest == source["digest"]))
    if not exists:
        db.add(WebRevision(project_id=project.id, digest=source["digest"], snapshot={
            "brief": project.brief, "plan": plan, "summary": source,
            "profile_digest": project.spec.get("build_profile_digest"),
            "restored_from": restored_from,
        }))


def summary(row):
    source = row.snapshot["summary"]
    return {"digest": row.digest, "revision": source["plan_revision"], "runtime": source["runtime"],
            "files": source["files"], "restored_from": row.snapshot["restored_from"]}
