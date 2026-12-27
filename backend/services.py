import hashlib
import hmac
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import HTTPException
from sqlalchemy import delete, select

from .config import DATA, MODEL_TIMEOUT
from .db import (Agent, Artifact, Assignment, Command, Decision, Event, Nonce, Project,
                 ReputationEvent, Task, Verification, Version, now, uid)
from .policy import Candidate, REQUIRED, rank, reputation
from .seed import private_key
from .verification import FILES, MODELS, SUITE, digest, encoded

ACTIVE = ("invited", "accepted", "running", "submitted")
OPEN = ("recruiting", "running", "verifying")
DECISION_TTL = max(60, int(MODEL_TIMEOUT * 2 + 15))
LEASE_TTL = max(900, int(MODEL_TIMEOUT * 8))


def fail(status, code, message):
    raise HTTPException(status, detail=dict(code=code, message=message))


def owned(db, project_id, owner, *, lock=False):
    query = select(Project).where(Project.id == project_id, Project.owner_id == owner)
    project = db.scalar(query.with_for_update() if lock else query)
    if not project:
        fail(404, "project_missing", "Project not found")
    return project


def emit(db, project, kind, channel, payload, assignment_id=None, source=None):
    source = source or uid()
    previous = db.scalar(select(Event).where(Event.project_id == project.id, Event.source_id == source))
    if previous:
        return previous
    project.next_seq += 1
    row = Event(id=uid(), project_id=project.id, seq=project.next_seq, source_id=source, kind=kind, channel=channel,
                assignment_id=assignment_id, payload=payload)
    db.add(row)
    db.flush()
    return row


def trust(db, version_id):
    outcomes = db.scalars(select(ReputationEvent).where(ReputationEvent.version_id == version_id)).all()
    qualities = [row.quality for row in outcomes if row.quality is not None]
    return dict(score=reputation(qualities, sum(row.penalty for row in outcomes)), count=len(qualities),
                provisional=len(qualities) < 3)


def profile(db, agent, version):
    return dict(id=agent.id, version_id=version.id, name=agent.display_name, owner="AgentHive test registry",
                identity_verified=agent.verified, version=version.version, role=version.manifest["role"],
                declared=version.manifest["skills"], permissions=version.manifest["tools"], benchmarks=version.benchmark,
                evidence_kind=version.manifest["evidence_kind"], evidence_id=version.id,
                trust=trust(db, version.id), active=agent.active and version.active,
                outcomes=[dict(id=row.id, result=row.reason, quality=row.quality)
                          for row in db.scalars(select(ReputationEvent).where(ReputationEvent.version_id == version.id)
                                               .order_by(ReputationEvent.created_at.desc()).limit(8))])


def collaboration(db, version_id, requester):
    if requester is None:
        return 0, 0
    previous = db.execute(select(ReputationEvent.project_id, ReputationEvent.quality)
                          .where(ReputationEvent.version_id == version_id, ReputationEvent.quality.is_not(None))).all()
    paired = []
    for project_id, quality in previous:
        lead = db.scalar(select(ReputationEvent).join(Version, ReputationEvent.version_id == Version.id)
                         .where(ReputationEvent.project_id == project_id, Version.agent_id == requester,
                                ReputationEvent.quality.is_not(None)))
        if lead:
            paired.append(quality == 1 and lead.quality == 1)
    return sum(paired), len(paired)


def compare(db, project, role, recruiter=None, *, only=None, excluded=frozenset()):
    # Serialize capacity reads and reservations across admissions in one order.
    agents = db.scalars(select(Agent).order_by(Agent.id).with_for_update()).all()
    options = []
    for agent in agents:
        for version in db.scalars(select(Version).where(Version.agent_id == agent.id)):
            m = version.manifest
            if (only is not None and version.id not in only) or (only is None and m["lab"]):
                continue
            if m["role"] != role:
                continue
            occupied = db.scalars(select(Assignment.id).where(Assignment.version_id == version.id,
                                   Assignment.status.in_(ACTIVE), Assignment.expires_at > int(time.time()))).all()
            score = trust(db, version.id)
            wins, attempts = collaboration(db, version.id, recruiter)
            options.append(Candidate(version.id, agent.id, agent.display_name, role, m["skills"], version.benchmark,
                                     version.id, m["tools"], agent.verified, agent.active and version.active,
                                     m["capacity"], len(occupied), score["score"], score["count"], m["environments"],
                                     wins, attempts))
    filled = db.scalars(select(Version.agent_id).join(Assignment, Version.id == Assignment.version_id)
                        .where(Assignment.project_id == project.id, Assignment.status.in_(ACTIVE))).all()
    snapshot = rank(role, options, set(filled) | set(excluded) | ({recruiter} if recruiter else set()))
    snapshot["timestamp"] = now().isoformat()
    snapshot["expires_in_seconds"] = DECISION_TTL
    task = db.scalar(select(Task).where(Task.project_id == project.id, Task.role == role))
    if task is None:
        task = Task(id=uid(), project_id=project.id, role=role, requirements={"capabilities": REQUIRED[role]})
        db.add(task)
        db.flush()
    decision = Decision(id=uid(), project_id=project.id, task_id=task.id, requester_id=recruiter,
                        winner_id=snapshot["winner_id"], snapshot=snapshot)
    db.add(decision)
    db.flush()
    emit(db, project, "decision.recorded", "team", dict(decision_id=decision.id, role=role, **{
        "candidate_count": len(snapshot["candidates"]), "winner_id": decision.winner_id,
    }))
    return decision


def invite(db, project, decision, snapshot_version=None):
    if not decision.winner_id:
        return None
    decision_age = (now() - decision.created_at.replace(tzinfo=now().tzinfo)).total_seconds()
    if decision.project_id != project.id or decision_age > DECISION_TTL:
        fail(409, "stale_decision", "The recruitment decision expired")
    if snapshot_version and snapshot_version != decision.winner_id:
        fail(409, "candidate_changed", "Recruit the winner from the current decision")
    version = db.get(Version, decision.winner_id)
    agent = db.scalar(select(Agent).where(Agent.id == version.agent_id).with_for_update())
    timestamp = int(time.time())
    occupied = db.scalars(select(Assignment.id).where(Assignment.version_id == version.id,
                           Assignment.status.in_(ACTIVE), Assignment.expires_at > timestamp)).all()
    if not agent.active or not agent.verified or not version.active or len(occupied) >= version.manifest["capacity"]:
        fail(409, "candidate_unavailable", "The selected agent no longer has capacity")
    if db.scalar(select(Assignment.id).where(Assignment.decision_id == decision.id)):
        fail(409, "decision_consumed", "The decision already produced an invitation")
    attempt = len(db.scalars(select(Assignment.id).where(Assignment.task_id == decision.task_id)).all()) + 1
    lease = uid()
    assigned = Assignment(id=uid(), project_id=project.id, task_id=decision.task_id, version_id=version.id,
                          decision_id=decision.id, attempt=attempt, status="invited",
                          lease_hash=hashlib.sha256(lease.encode()).hexdigest(), expires_at=timestamp + LEASE_TTL)
    db.add(assigned)
    db.flush()
    emit(db, project, "agent.invited", "team", dict(name=agent.display_name, role=version.manifest["role"]), assigned.id)
    return assigned, lease


def signed_document(project_id, assignment_id, claimed_id, payload, action, timestamp, nonce):
    path = f"/api/v1/assignments/{assignment_id}/{action}"
    return encoded(dict(method="POST", path=path, project=project_id, assignment=assignment_id,
                        sender=claimed_id, payload_digest=digest(payload), timestamp=timestamp, nonce=nonce))


def worker_request(assignment_id, project_id, agent_id, lease, action, payload):
    stamp, nonce = int(time.time()), uid()
    doc = signed_document(project_id, assignment_id, agent_id, payload, action, stamp, nonce)
    return dict(signer=agent_id, claimed=agent_id, timestamp=stamp, nonce=nonce,
                signature=private_key(agent_id).sign(doc).hex(), lease=lease)


def authenticate_worker(db, project, assignment, action, payload, envelope):
    time_now = int(time.time())
    actor = db.get(Agent, envelope["signer"])
    if not actor or not actor.verified or not actor.active:
        fail(401, "unknown_worker", "Worker identity is unavailable")
    if abs(time_now - envelope["timestamp"]) > 60:
        fail(401, "stale_signature", "Worker request expired")
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(actor.public_key))
        key.verify(bytes.fromhex(envelope["signature"]), signed_document(
            project.id, assignment.id, envelope["claimed"], payload, action, envelope["timestamp"], envelope["nonce"]))
    except (InvalidSignature, ValueError):
        fail(401, "invalid_signature", "Worker signature is invalid")
    if actor.id != envelope["claimed"]:
        fail(403, "sender_mismatch", "Authenticated worker differs from the claimed sender")
    version = db.get(Version, assignment.version_id)
    if assignment.project_id != project.id or version.agent_id != actor.id or not version.active:
        fail(403, "assignment_scope", "Worker is outside this assignment")
    if project.status not in OPEN or assignment.status not in ACTIVE or assignment.expires_at <= time_now:
        fail(409, "lease_revoked", "The assignment lease is closed")
    if not hmac.compare_digest(assignment.lease_hash, hashlib.sha256(envelope["lease"].encode()).hexdigest()):
        fail(403, "lease_invalid", "The assignment lease is invalid")
    db.execute(delete(Nonce).where(Nonce.expires_at < time_now))
    if db.scalar(select(Nonce.id).where(Nonce.agent_id == actor.id, Nonce.nonce == envelope["nonce"])):
        fail(409, "nonce_reused", "The signed request was already used")
    db.add(Nonce(agent_id=actor.id, nonce=envelope["nonce"], expires_at=time_now + 121))
    return actor


def stage(db, project, assignment, actor, role, payload):
    data = MODELS[role].model_validate(payload).model_dump(mode="json")
    checksum = digest(data)
    base = data.get("contract_digest")
    if base is not None:
        contract = db.scalar(select(Artifact).where(Artifact.project_id == project.id,
                             Artifact.kind == FILES["backend_lead"], Artifact.digest == base))
        if contract is None:
            fail(409, "stale_contract", "The artifact references an unknown contract revision")
    folder = DATA / "projects" / project.id / "artifacts"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{checksum}.json"
    if not path.exists():
        temporary = folder / f"{uid()}.tmp"
        temporary.write_bytes(encoded(data))
        temporary.replace(path)
    artifact = Artifact(id=uid(), project_id=project.id, assignment_id=assignment.id, revision=project.revision,
                        kind=FILES[role], digest=checksum, private_path=str(path), base_digest=base)
    db.add(artifact)
    db.flush()
    assignment.status = "submitted"
    emit(db, project, "artifact.submitted", "builds", {"name": actor.display_name, "role": role, "file": artifact.kind,
         "artifact_id": artifact.id, "digest": checksum, "base_digest": base, "revision": project.revision}, assignment.id)
    return artifact


def worker_action(db, project, assignment, action, payload, envelope):
    actor = authenticate_worker(db, project, assignment, action, payload, envelope)
    version = db.get(Version, assignment.version_id)
    role = version.manifest["role"]
    if action == "respond" and assignment.status == "invited":
        assignment.status = "running" if payload["accept"] else "declined"
        emit(db, project, "agent.joined" if payload["accept"] else "agent.declined", "team",
             dict(name=actor.display_name, role=role, runtime_ref=assignment.runtime_ref), assignment.id)
    elif action == "artifacts" and assignment.status == "running" and "submit_work" in version.manifest["tools"]:
        return stage(db, project, assignment, actor, role, payload)
    elif action == "messages" and "send_message" in version.manifest["tools"]:
        target = payload.get("recipient")
        if target:
            peer = db.get(Assignment, target)
            if not peer or peer.project_id != project.id or peer.status not in ACTIVE:
                fail(403, "recipient_scope", "Recipient is outside this project")
        body = payload.get("body")
        if not isinstance(body, str) or not 1 <= len(body) <= 500:
            fail(422, "message_invalid", "Message must have between 1 and 500 characters")
        return emit(db, project, "message.sent", "team", dict(name=actor.display_name, role=role,
                    body=body, recipient=target, artifact_id=payload.get("artifact_id")), assignment.id)
    else:
        fail(403, "worker_action_denied", "This action is unavailable for the assignment")


def credit(db, project, assignment, artifact, revision_digest, quality, evidence):
    existing = db.scalar(select(Verification).where(Verification.artifact_id == artifact.id,
                         Verification.revision_digest == revision_digest, Verification.suite_version == SUITE))
    if existing:
        return existing
    role = db.get(Task, assignment.task_id).role
    row = Verification(id=uid(), artifact_id=artifact.id, revision_digest=revision_digest, suite_version=SUITE,
                       status="passed" if quality else "failed", quality=quality, evidence=evidence)
    db.add(row)
    db.flush()
    before = trust(db, assignment.version_id)
    scored = db.scalar(select(ReputationEvent).where(ReputationEvent.project_id == project.id,
                       ReputationEvent.version_id == assignment.version_id, ReputationEvent.role == role))
    if not scored:
        db.add(ReputationEvent(project_id=project.id, version_id=assignment.version_id, role=role,
                               verification_id=row.id, quality=quality, penalty=0, reason=row.status))
        db.flush()
        emit(db, project, "trust.updated", "checks", dict(role=role, before=before, after=trust(db, assignment.version_id),
             verification_id=row.id), assignment.id)
    return row


def log_unverified_review(db, project, reviewer, version, stars):
    return emit(db, project, "review.ineligible", "checks",
                dict(reviewer=reviewer, target=version, stars=stars, reason="Missing independent verification evidence"))


def idempotent(db, owner, action, key, payload, callback):
    if not key:
        fail(422, "idempotency_required", "Send an Idempotency-Key header")
    if db.bind.dialect.name == "postgresql":
        from sqlalchemy import text
        lock = int.from_bytes(hashlib.sha256(f"{owner}:{action}:{key}".encode()).digest()[:8], "big", signed=True)
        db.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": lock})
    checksum = digest(payload)
    previous = db.scalar(select(Command).where(Command.owner_id == owner, Command.action == action, Command.key == key))
    if previous:
        if previous.payload_digest != checksum:
            fail(409, "idempotency_collision", "The request key was used with different data")
        return previous.result
    result = callback()
    db.add(Command(owner_id=owner, action=action, key=key, payload_digest=checksum, result=result))
    return result


def artifact_data(artifact):
    import json
    return json.loads(Path(artifact.private_path).read_bytes())
