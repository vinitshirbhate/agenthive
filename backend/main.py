import asyncio
import logging
import re
import secrets
import subprocess
from contextlib import asynccontextmanager
from datetime import timezone
from difflib import unified_diff
from typing import Annotated, Literal
from uuid import UUID, uuid5, NAMESPACE_URL

import httpx
from fastapi import APIRouter, Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from starlette.exceptions import HTTPException

from .config import (DATA, EXECUTION_PROVIDER, FRONTEND_ORIGIN, LAB_MODE, LOCAL_AUTH, LOCAL_WEB_BUILD, MODEL_PROVIDER,
                     SUPABASE_KEY, SUPABASE_URL)
from .db import Agent, Artifact, Assignment, BuildRun, Command, Decision, Event, Incident, PreviewRun, Project, SwarmRun, Task, Version, WebRevision, transaction, uid
from .lab import assert_exportable, run_lab
from .local_codex import connection as local_codex
from .runtime import adapter
from .seed import LOCAL_OWNER
from .services import ACTIVE, OPEN, artifact_data, emit, fail, idempotent, owned, profile, worker_action
from .starter.app import create_app
from .verification import digest, encoded
from .web_plan import generate_web_plan
from .web_source import RUNTIMES, SourceDraft, generate_source, load_source, save_source
from .build_profiles import BUILD_PROFILES, ProfileId, profile_digest
from .build_jobs import ACTIVE as ACTIVE_BUILD_RUN, plan_error, public_run, transition
from .web_build import export_source_bundle
from .web_swarm import initial_tasks
from .sandboxes import SandboxError
from .web_history import remember_revision, summary as revision_summary
from .preview_gateway import ACTIVE as ACTIVE_PREVIEW, clock, hash_token, preview_url, public_preview, ready

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifecycle(_app):
    # The structured runtime has one scheduler process. Open leases cannot
    # survive a process restart because per-assignment credentials are in memory.
    with transaction(write=True) as db:
        for project in db.scalars(select(Project).where(Project.lab.is_(False),
                                  Project.status.in_(OPEN + ("paused", "pausing", "stopping"))).with_for_update()):
            project.status = "stop_unconfirmed" if project.status == "stopping" else "blocked"
            for assignment in db.scalars(select(Assignment).where(Assignment.project_id == project.id,
                                         Assignment.status.in_(ACTIVE))):
                assignment.status = "cancelled"
                assignment.expires_at = 0
            emit(db, project, "project.blocked", "team", {"reason": "The scheduler restarted and revoked the old leases"})
    yield
    await local_codex.stop_sign_in()
    for project_id in tuple(adapter.runs):
        await adapter.cancel(project_id)


app = FastAPI(title="AgentHive", version="1.0.0", lifespan=lifecycle)
app.add_middleware(CORSMiddleware, allow_origins=[FRONTEND_ORIGIN], allow_methods=["GET", "POST", "DELETE"],
                   allow_headers=["Authorization", "Content-Type", "Idempotency-Key"])
api = APIRouter(prefix="/api/v1")


@app.exception_handler(HTTPException)
async def api_error(request, error):
    detail = error.detail if isinstance(error.detail, dict) else {"code": "http_error", "message": str(error.detail)}
    return JSONResponse({**detail, "request_id": uid()}, status_code=error.status_code, headers=error.headers)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, error):
    return JSONResponse(dict(code="invalid_input", message="Check the submitted fields", request_id=uid()), status_code=422)


async def authenticate(authorization: Annotated[str | None, Header()] = None):
    if not authorization or not authorization.startswith("Bearer "):
        fail(401, "sign_in_required", "Sign in to open the workspace")
    token = authorization.removeprefix("Bearer ")
    if LOCAL_AUTH and token in {"agenthive-local-test", "agenthive-local-isolation-test"}:
        return LOCAL_OWNER if token == "agenthive-local-test" else str(uuid5(NAMESPACE_URL, token))
    if not SUPABASE_URL or not SUPABASE_KEY:
        fail(401, "auth_unavailable", "Supabase test sign-in is unavailable")
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
            response = await client.get(SUPABASE_URL + "/auth/v1/user",
                                        headers={"Authorization": authorization, "apikey": SUPABASE_KEY})
        if not response.is_success:
            fail(401, "invalid_session", "The test session expired or is invalid")
        return str(UUID(response.json()["id"]))
    except (httpx.HTTPError, KeyError, ValueError):
        fail(503, "auth_unavailable", "The test authentication service is unavailable")


Owner = Annotated[str, Depends(authenticate)]
Key = Annotated[str | None, Header(alias="Idempotency-Key", max_length=100)]


def require_local_codex_owner(owner):
    if not LOCAL_WEB_BUILD or owner != LOCAL_OWNER:
        fail(404, "local_codex_unavailable", "Local Codex is available only to the owner of this single-user lab.")


def require_local_model_owner(owner):
    if MODEL_PROVIDER == "local-codex":
        require_local_codex_owner(owner)


@api.get("/ai/connections")
async def ai_connections(owner: Owner):
    require_local_codex_owner(owner)
    return {"codex": await local_codex.status()}


@api.post("/ai/connections/openai/connect", status_code=202)
async def connect_codex(owner: Owner):
    require_local_codex_owner(owner)
    with transaction() as db:
        if db.scalar(select(BuildRun.id).where(BuildRun.status.in_(ACTIVE_BUILD_RUN)).limit(1)):
            fail(409, "local_web_build_busy", "Wait for the current build to finish before connecting Codex.")
    return {"codex": await local_codex.connect()}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Brief(Input):
    brief: str = Field(min_length=8, max_length=800)


class Plan(Input):
    categories: str = Field(default="Food, Transit, Other", min_length=1, max_length=120)


class Start(Input):
    revision: int = Field(ge=1)


class BuildStart(Start):
    swarm: bool = False


class PreviewStart(Input):
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class RevisionRestore(Start):
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class WebPlanRequest(Input):
    brief: str = Field(min_length=8, max_length=800)
    revision: int = Field(ge=0)
    runtime: ProfileId | None = None
    base_digest: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    repair_run_id: UUID | None = None


class Message(Input):
    body: str = Field(min_length=1, max_length=500)
    recipient: UUID | None = None


class LabInput(Input):
    scenario: Literal["impersonation", "fake_reviews", "bad_work"]


class WorkerEnvelope(Input):
    signer: UUID
    claimed: UUID
    timestamp: int
    nonce: str = Field(pattern=r"^[0-9a-f-]{36}$")
    signature: str = Field(pattern=r"^[0-9a-f]{128}$")
    lease: str = Field(max_length=64)


class WorkerSubmission(Input):
    payload: dict
    envelope: WorkerEnvelope


EXPENSE_WORKFLOW = [
    dict(role="backend_lead", title="Publish expense contract", depends_on=[]),
    dict(role="frontend", title="Build the dashboard", depends_on=["backend_lead"]),
    dict(role="qa", title="Write acceptance cases", depends_on=["backend_lead"]),
    dict(role="verification", title="Verify integrated revision", depends_on=["backend_lead", "frontend", "qa"]),
]


def project_output(row):
    return dict(id=row.id, brief=row.brief, spec=row.spec, status=row.status, revision=row.revision, mode=row.mode,
                accepted_commit=row.accepted_commit, created_at=row.created_at.replace(tzinfo=timezone.utc).isoformat(),
                last_sequence=row.next_seq)


def event_output(row):
    return dict(id=row.id, seq=row.seq, source_id=row.source_id, kind=row.kind, channel=row.channel,
                assignment_id=row.assignment_id, payload=row.payload,
                created_at=row.created_at.replace(tzinfo=timezone.utc).isoformat())


@api.get("/config")
def runtime_config():
    return dict(local_test_auth=LOCAL_AUTH, mode="replay" if MODEL_PROVIDER == "replay" else "live",
                lab_mode=LAB_MODE, execution_provider=EXECUTION_PROVIDER)


@api.get("/build-profiles")
def build_profiles(owner: Owner):
    return [{"id": key, "description": profile.description, "entry": profile.entry,
             "required_files": profile.required_files, "toolchain": profile.toolchain,
             "check": "command_exit" if profile.health is None else "http"}
            for key, profile in BUILD_PROFILES.items()]


@api.get("/agents")
def agents(owner: Owner):
    with transaction() as db:
        rows = db.execute(select(Agent, Version).join(Version, Version.agent_id == Agent.id)
                          .where(Version.active.is_(True)).order_by(Agent.display_name)).all()
        return [profile(db, agent, version) for agent, version in rows if not version.manifest["lab"]]


@api.get("/agents/{agent_id}")
def agent_detail(agent_id: UUID, owner: Owner):
    with transaction() as db:
        agent = db.get(Agent, str(agent_id))
        version = db.scalar(select(Version).where(Version.agent_id == str(agent_id), Version.active.is_(True)))
        if not agent or not version or version.manifest["lab"]:
            fail(404, "agent_missing", "Agent profile not found")
        return profile(db, agent, version)


@api.get("/projects")
def projects(owner: Owner):
    with transaction() as db:
        return [project_output(row) for row in db.scalars(select(Project).where(
            Project.owner_id == owner, Project.lab.is_(False)).order_by(Project.created_at.desc()).limit(50))]


@api.post("/projects", status_code=201)
def create(body: Brief, owner: Owner, key: Key = None):
    with transaction(write=True) as db:
        def create_once():
            brief = body.brief.strip()
            if len(brief) < 8:
                fail(422, "brief_invalid", "Describe what you would like to build")
            project = Project(id=uid(), owner_id=owner, brief=brief, spec={},
                              mode="replay" if MODEL_PROVIDER == "replay" else "live")
            db.add(project)
            db.flush()
            emit(db, project, "project.created", "team", {})
            return project_output(project)
        return idempotent(db, owner, "create", key, body.model_dump(), create_once)


@api.get("/projects/{project_id}")
def retrieve(project_id: UUID, owner: Owner):
    with transaction() as db:
        project = owned(db, str(project_id), owner)
        decisions = db.scalars(select(Decision).where(Decision.project_id == project.id).order_by(Decision.created_at))
        assignments = db.execute(
            select(Assignment, Task, Agent).join(Task, Assignment.task_id == Task.id)
            .join(Version, Assignment.version_id == Version.id).join(Agent, Version.agent_id == Agent.id)
            .where(Assignment.project_id == project.id).order_by(Assignment.created_at)).all()
        artifacts = db.scalars(select(Artifact).where(Artifact.project_id == project.id)).all()
        workflow = project.spec.get("workflow", EXPENSE_WORKFLOW if project.spec.get("supported") else [])
        latest_build = None
        current_preview = None
        if LOCAL_WEB_BUILD and owner == LOCAL_OWNER:
            latest_build = db.scalar(select(BuildRun).where(BuildRun.project_id == project.id)
                                     .order_by(BuildRun.created_at.desc(), BuildRun.id.desc()).limit(1))
            current_preview = db.scalar(select(PreviewRun).where(PreviewRun.project_id == project.id)
                                        .order_by(PreviewRun.created_at.desc(), PreviewRun.id.desc()).limit(1))
        return {**project_output(project), "build_run": (
                    public_run(latest_build, db.get(SwarmRun, latest_build.id)) if latest_build else None),
                "web_preview": public_preview(current_preview) if current_preview else None,
                "workflow": workflow, "workflow_recorded": "workflow" in project.spec,
                "web_planning_enabled": MODEL_PROVIDER != "replay" and (MODEL_PROVIDER != "local-codex" or owner == LOCAL_OWNER),
                "execution_enabled": EXECUTION_PROVIDER != "disabled",
                "local_web_build_enabled": LOCAL_WEB_BUILD and owner == LOCAL_OWNER,
                "local_codex_planning": MODEL_PROVIDER == "local-codex" and owner == LOCAL_OWNER,
                "build_profiles": list(BUILD_PROFILES), "draft_profiles": list(RUNTIMES),
                "decisions": [{"id": row.id, "requester_id": row.requester_id, **row.snapshot} for row in decisions],
                "team": [dict(id=row.id, role=task.role, name=agent.display_name, agent_id=agent.id, status=row.status,
                              attempt=row.attempt, decision_id=row.decision_id, task_id=task.id)
                         for row, task, agent in assignments],
                "artifacts": [dict(id=row.id, file=row.kind, digest=row.digest, revision=row.revision,
                                   assignment_id=row.assignment_id) for row in artifacts]}


@api.post("/projects/{project_id}/plan")
def plan(project_id: UUID, body: Plan, owner: Owner, key: Key = None):
    with transaction(write=True) as db:
        def calculate():
            project = owned(db, str(project_id), owner, lock=True)
            if project.spec.get("workflow_version") == "web-v1":
                fail(409, "workflow_changed", "Use the web plan editor for this project")
            if project.status not in ("draft", "planning"):
                fail(409, "plan_frozen", "This project plan is frozen")
            categories = [category.strip() for category in body.categories.split(",")]
            if len(categories) > 8 or not all(re.fullmatch(r"[A-Za-z][A-Za-z0-9 &-]{0,29}", cat) for cat in categories):
                fail(422, "categories_invalid", "Enter up to eight category names separated by commas")
            words = set(re.findall(r"[a-z]+", project.brief.lower()))
            supported = bool(words & {"expense", "expenses", "spending", "transaction", "transactions", "budget", "money"})
            project.spec = dict(supported=supported, currency="INR", users="Single user", storage="Local SQLite",
                                categories=categories, goal="Track expenses and show monthly category totals" if supported else project.brief,
                                acceptance=["Create, list and delete expenses", "Reject malformed or nonpositive amounts",
                                            "Show category totals for the selected calendar month", "Persist after reload"] if supported else
                                ["Identify the main user and their first action", "Choose one usable output and define an example",
                                 "Write the expected result and one failure case"])
            project.spec = {**project.spec, "workflow": EXPENSE_WORKFLOW if supported else []}
            project.status = "planning"
            project.revision += 1
            emit(db, project, "plan.prepared", "team", {"revision": project.revision, "supported": supported})
            return project_output(project)
        return idempotent(db, owner, f"plan:{project_id}", key, body.model_dump(), calculate)


@api.post("/projects/{project_id}/web-plan")
async def web_plan(project_id: UUID, body: WebPlanRequest, owner: Owner, key: Key = None):
    require_local_model_owner(owner)
    payload = body.model_dump(mode="json", exclude_none=True)
    action = f"web-plan:{project_id}"
    brief = body.brief.strip()
    if len(brief) < 8:
        fail(422, "brief_invalid", "Describe what you would like to build")
    if not key:
        fail(422, "idempotency_required", "Send an Idempotency-Key header")
    if body.runtime and body.runtime not in BUILD_PROFILES:
        fail(422, "build_runtime_unsupported", "Choose an available build profile")
    if body.base_digest and body.repair_run_id:
        fail(422, "revision_invalid", "Choose either a passing base revision or a failed run to repair.")

    def check(project):
        if project.lab or project.status not in ("draft", "planning"):
            fail(409, "plan_frozen", "This project plan is frozen")
        if project.revision != body.revision:
            fail(409, "stale_plan", "Refresh the project before editing its plan")
        if body.base_digest:
            source = project.spec.get("source_draft") or {}
            if not source.get("startup_checked") or source.get("digest") != body.base_digest:
                fail(409, "revision_unavailable", "Request changes from the current checked revision.")

    with transaction() as db:
        project = owned(db, str(project_id), owner)
        previous = db.scalar(select(Command).where(Command.owner_id == owner, Command.action == action, Command.key == key))
        if previous:
            if previous.payload_digest != digest(payload):
                fail(409, "idempotency_collision", "The request key was used with different data")
            return previous.result
        check(project)
        base_context = None
        base_digest = body.base_digest
        required_checks = None
        runtime = body.runtime
        if body.base_digest:
            require_local_codex_owner(owner)
            source = project.spec["source_draft"]
            runtime = source["runtime"]
            if body.runtime and body.runtime != runtime:
                fail(422, "stack_change_unsupported", "Start a new project to change the runtime of an existing build.")
            current_plan = project.spec["web_plan"]
            base_context = {"brief": project.brief, "features": current_plan["deliverable"],
                            "checks": current_plan.get("acceptance", []),
                            "files": [file["path"] for file in source["files"]]}
        elif body.repair_run_id:
            require_local_codex_owner(owner)
            run = db.get(BuildRun, str(body.repair_run_id))
            if not run or run.project_id != project.id:
                fail(404, "build_run_missing", "Build run not found.")
            if run.status != "failed" or run.revision != project.revision or not run.verification:
                fail(409, "repair_unavailable", "Select a functional failure from the current plan.")
            if any(case.get("error") == "browser_unavailable" for case in run.verification["cases"]):
                fail(409, "repair_unavailable", "Fix the browser verifier setup before planning a code repair.")
            current_plan = project.spec["web_plan"]
            runtime = current_plan["runtime"]
            if body.runtime and body.runtime != runtime:
                fail(422, "stack_change_unsupported", "The repair must use the current build profile.")
            base_digest = run.verification["digest"]
            try:
                failed = load_source(DATA, project.id, base_digest)
            except (OSError, ValueError):
                fail(409, "revision_unavailable", "The failed source is no longer available.")
            required_checks = current_plan.get("acceptance", [])
            base_context = {"brief": project.brief, "features": current_plan["deliverable"], "checks": required_checks,
                            "failed_checks": [case for case in run.verification["cases"] if not case["passed"]],
                            "files": [file["path"] for file in failed["files"]]}
    if MODEL_PROVIDER == "replay":
        fail(503, "planner_unavailable", "Configure a live model to generate a web project plan")
    try:
        if base_context:
            plan = await generate_web_plan(brief, runtime=runtime, previous=base_context)
        else:
            plan = await generate_web_plan(brief, runtime=runtime) if runtime else await generate_web_plan(brief)
        plan_data = plan.model_dump(mode="json")
        if required_checks and plan.tasks:
            valid = {task.id for task in plan.tasks}
            first = next((task.id for task in plan.tasks if task.role != "qa"), plan.tasks[0].id)
            plan_data["acceptance"] = [{**case, "task_id": case["task_id"] if case["task_id"] in valid else first}
                                       for case in required_checks]
    except (httpx.TimeoutException, TimeoutError):
        fail(504, "planner_timeout", "The planning model took too long. Try a shorter brief or a faster model.")
    except SandboxError as error:
        fail(502, "codex_planner_failed", str(error))
    except (httpx.HTTPError, ValueError, TypeError, LookupError) as error:
        logger.warning("Web plan generation failed: %s", type(error).__name__)
        fail(502, "planner_failed", "The planning model could not return a valid plan. Try again.")

    with transaction(write=True) as db:
        def save():
            project = owned(db, str(project_id), owner, lock=True)
            check(project)
            if LOCAL_WEB_BUILD and owner == LOCAL_OWNER:
                remember_revision(db, project)
            project.brief = brief
            project.spec = {"workflow_version": "web-v1", "web_plan": plan_data,
                            "build_profile_digest": profile_digest(plan.runtime)}
            if base_digest and plan.runtime != "unsupported":
                project.spec["base_source_digest"] = base_digest
            project.status = "planning"
            project.revision += 1
            emit(db, project, "plan.prepared", "team", {"revision": project.revision, "workflow_version": "web-v1",
                                                         "supported": plan.runtime != "unsupported"})
            return project_output(project)
        return idempotent(db, owner, action, key, payload, save)


@api.post("/projects/{project_id}/start", status_code=202)
async def start(project_id: UUID, body: Start, owner: Owner, key: Key = None):
    require_local_model_owner(owner)
    dispatch = False
    with transaction(write=True) as db:
        def schedule():
            nonlocal dispatch
            project = owned(db, str(project_id), owner, lock=True)
            if EXECUTION_PROVIDER == "disabled":
                fail(503, "execution_disabled", "Project builds are disabled in this workspace")
            if project.status not in ("planning", "blocked") or project.revision != body.revision:
                fail(409, "stale_plan", "Refresh the project before starting")
            if project.spec.get("workflow_version") == "web-v1":
                web = project.spec["web_plan"]
                if web["runtime"] == "unsupported":
                    fail(422, "unsupported_brief", web["reason"])
                fail(409, "web_execution_unavailable", "Web project execution is not configured")
            if not project.spec.get("supported") or project.lab:
                fail(422, "unsupported_brief", "Execution supports synthetic expense trackers")
            if project.mode != ("replay" if MODEL_PROVIDER == "replay" else "live"):
                fail(409, "runtime_changed", "The configured test runtime changed. Create a fresh project.")
            if project.status == "blocked":
                if project.revision >= 3:
                    fail(409, "retry_limit", "This project reached its retry limit")
                project.revision += 1
            project.status = "recruiting"
            operation = emit(db, project, "recruitment.started", "team", {"revision": project.revision})
            dispatch = True
            return dict(operation_id=operation.id, status=project.status)
        result = idempotent(db, owner, f"start:{project_id}", key, body.model_dump(), schedule)
        spec = owned(db, str(project_id), owner).spec
    if dispatch:
        adapter.start(str(project_id), spec)
    return result


@api.post("/projects/{project_id}/web-plan/approve")
def approve_web_plan(project_id: UUID, body: Start, owner: Owner, key: Key = None):
    with transaction(write=True) as db:
        def approve():
            project = owned(db, str(project_id), owner, lock=True)
            if project.status != "planning" or project.revision != body.revision:
                fail(409, "stale_plan", "Refresh the project before approving its plan")
            plan = project.spec.get("web_plan")
            if not plan:
                fail(409, "web_plan_missing", "Generate a web project plan before approving it")
            if plan["runtime"] == "unsupported":
                fail(422, "unsupported_brief", plan["reason"])
            if project.spec.get("approved_revision") != project.revision:
                project.spec = {**project.spec, "approved_revision": project.revision}
                emit(db, project, "plan.approved", "team", {"revision": project.revision})
            return project_output(project)
        return idempotent(db, owner, f"approve-web-plan:{project_id}", key, body.model_dump(), approve)


@api.post("/projects/{project_id}/web-source")
async def draft_web_source(project_id: UUID, body: Start, owner: Owner):
    require_local_model_owner(owner)

    def approved(project):
        plan = project.spec.get("web_plan")
        if project.status != "planning" or project.revision != body.revision or project.spec.get("approved_revision") != body.revision:
            fail(409, "approval_required", "Approve the current web plan before generating source")
        if not plan or plan["runtime"] not in RUNTIMES:
            fail(422, "source_runtime_unsupported", "Source drafts currently support static sites and Python web apps")
        return plan

    with transaction() as db:
        project = owned(db, str(project_id), owner)
        plan = approved(project)
        if existing := project.spec.get("source_draft"):
            return existing
        brief = project.brief
    if MODEL_PROVIDER == "replay":
        fail(503, "source_model_unavailable", "Configure a live model to draft source")
    try:
        draft = await generate_source(brief, plan)
        record = draft.revision(plan, body.revision)
    except (httpx.TimeoutException, TimeoutError):
        fail(504, "source_model_timeout", "The source model took too long. Try again.")
    except (httpx.HTTPError, ValueError, TypeError, LookupError, SandboxError) as error:
        logger.warning("Web source generation failed: %s", type(error).__name__)
        fail(502, "source_generation_failed", "The model did not return a valid source draft")

    with transaction(write=True) as db:
        project = owned(db, str(project_id), owner, lock=True)
        approved(project)
        if existing := project.spec.get("source_draft"):
            return existing
        save_source(DATA, project.id, record)
        summary = {key: record[key] for key in ("runtime", "entry", "plan_revision", "digest")}
        summary["files"] = [{key: file[key] for key in ("path", "task_id", "sha256")} for file in record["files"]]
        project.spec = {**project.spec, "source_draft": summary}
        emit(db, project, "source.drafted", "builds", {"revision": project.revision, "digest": record["digest"],
                                                       "files": len(record["files"])})
        return summary


@api.get("/projects/{project_id}/web-source")
def read_web_source(project_id: UUID, owner: Owner):
    with transaction() as db:
        project = owned(db, str(project_id), owner)
        summary = project.spec.get("source_draft")
        if not summary:
            fail(404, "source_draft_missing", "Generate source for the current plan first")
        try:
            return load_source(DATA, project.id, summary["digest"])
        except (OSError, ValueError, KeyError):
            fail(409, "source_draft_unavailable", "The saved source draft is unavailable or failed its integrity check")


@api.post("/projects/{project_id}/web-build", status_code=202)
def queue_web_build(project_id: UUID, body: BuildStart, owner: Owner, key: Key = None):
    require_local_codex_owner(owner)
    with transaction(write=True) as db:
        project = owned(db, str(project_id), owner, lock=True)

        def queue():
            error = plan_error(project, body.revision)
            if error:
                fail(422 if error[0] == "build_runtime_unsupported" else 409, *error)
            active = db.scalar(select(BuildRun).where(BuildRun.project_id == project.id,
                                                     BuildRun.status.in_(ACTIVE_BUILD_RUN)))
            if active:
                swarm = db.get(SwarmRun, active.id)
                if active.revision != body.revision or bool(swarm) != body.swarm:
                    fail(409, "local_web_build_busy", "Wait for or cancel the active build first.")
                return public_run(active, swarm)
            run = BuildRun(id=uid(), project_id=project.id, revision=body.revision, status="queued",
                           cancel_requested=False, profile_digest=profile_digest(project.spec["web_plan"]["runtime"]))
            db.add(run)
            swarm = None
            if body.swarm:
                db.flush()
                swarm = SwarmRun(id=run.id, tasks=initial_tasks(project.spec["web_plan"]))
                db.add(swarm)
            transition(db, project, run, "queued")
            return public_run(run, swarm)

        return idempotent(db, owner, f"web-build:{project_id}", key, body.model_dump(exclude_defaults=True), queue)


@api.get("/projects/{project_id}/web-build/runs/{run_id}")
def web_build_status(project_id: UUID, run_id: UUID, owner: Owner):
    require_local_codex_owner(owner)
    with transaction() as db:
        project = owned(db, str(project_id), owner)
        run = db.get(BuildRun, str(run_id))
        if not run or run.project_id != project.id:
            fail(404, "build_run_missing", "Build run not found")
        return public_run(run, db.get(SwarmRun, run.id))


@api.post("/projects/{project_id}/web-build/runs/{run_id}/cancel")
def cancel_web_build(project_id: UUID, run_id: UUID, owner: Owner):
    require_local_codex_owner(owner)
    with transaction(write=True) as db:
        project = owned(db, str(project_id), owner, lock=True)
        run = db.get(BuildRun, str(run_id))
        if not run or run.project_id != project.id:
            fail(404, "build_run_missing", "Build run not found")
        if run.status in ACTIVE_BUILD_RUN and not run.cancel_requested:
            run.cancel_requested = True
            if run.status == "queued":
                transition(db, project, run, "cancelled", message="Build cancelled before starting.")
            else:
                emit(db, project, "web_build.cancelling", "builds", {"run_id": run.id, "revision": run.revision})
        return public_run(run, db.get(SwarmRun, run.id))


@api.get("/projects/{project_id}/web-build/runs/{run_id}/tasks/{task_id}/handoff")
def read_build_handoff(project_id: UUID, run_id: UUID, task_id: ProfileId, owner: Owner):
    require_local_codex_owner(owner)
    with transaction() as db:
        project = owned(db, str(project_id), owner)
        run = db.get(BuildRun, str(run_id))
        swarm = db.get(SwarmRun, run.id) if run and run.project_id == project.id else None
        output = swarm.tasks.get(task_id, {}).get("output") if swarm else None
        if not output:
            fail(404, "build_handoff_missing", "No handoff was submitted for this task.")
    try:
        return load_source(DATA, project.id, output["digest"])
    except (OSError, ValueError, KeyError):
        fail(409, "build_handoff_unavailable", "The submitted handoff failed its integrity check.")


@api.get("/projects/{project_id}/web-build/export")
def export_web_build(project_id: UUID, owner: Owner, digest: str):
    with transaction() as db:
        project = owned(db, str(project_id), owner)
        summary = project.spec.get("source_draft", {})
        if (not summary.get("startup_checked") or summary.get("plan_revision") != project.revision
                or summary.get("digest") != digest):
            fail(409, "web_build_missing", "Run the startup check for the current source revision first")
    try:
        bundle = export_source_bundle(DATA, load_source(DATA, str(project_id), digest))
    except (OSError, ValueError, LookupError, subprocess.SubprocessError):
        fail(409, "bundle_unavailable", "The startup-checked source could not be exported")
    return Response(bundle, media_type="application/octet-stream",
                    headers={"Content-Disposition": 'attachment; filename="project.bundle"', "Cache-Control": "no-store"})


def owned_preview(db, project_id, preview_id, owner):
    project = owned(db, str(project_id), owner)
    run = db.get(PreviewRun, str(preview_id))
    if not run or run.project_id != project.id:
        fail(404, "preview_missing", "Preview not found.")
    return run


@api.post("/projects/{project_id}/web-previews", status_code=202)
def queue_preview(project_id: UUID, body: PreviewStart, owner: Owner):
    require_local_codex_owner(owner)
    with transaction(write=True) as db:
        project = owned(db, str(project_id), owner, lock=True)
        source = project.spec.get("source_draft") or {}
        if (source.get("digest") != body.digest or not source.get("startup_checked")
                or source.get("plan_revision") != project.revision or source.get("check_kind") == "command_exit"):
            fail(409, "preview_unavailable", "Build a web revision that passes its required checks first.")
        runtime = source["runtime"]
        pinned = profile_digest(runtime)
        if not pinned or not BUILD_PROFILES[runtime].health or (project.spec.get("build_profile_digest") or pinned) != pinned:
            fail(409, "preview_profile_changed", "Rebuild the web app with its current profile before previewing.")
        remember_revision(db, project)
        active = db.scalar(select(PreviewRun).where(PreviewRun.status.in_(ACTIVE_PREVIEW)).limit(1))
        if active:
            if active.project_id == project.id and active.digest == body.digest and active.expires_at > clock():
                return public_preview(active)
            fail(409, "preview_busy", "Close the current local preview or wait for its cleanup.")
        run = PreviewRun(id=uid(), project_id=project.id, digest=body.digest, profile_digest=pinned,
                         status="queued", expires_at=clock() + 600)
        db.add(run)
        return public_preview(run)


@api.post("/projects/{project_id}/web-previews/{preview_id}/ticket")
def issue_preview_ticket(project_id: UUID, preview_id: UUID, owner: Owner):
    require_local_codex_owner(owner)
    with transaction(write=True) as db:
        run = owned_preview(db, project_id, preview_id, owner)
        if not ready(db, run.id):
            fail(409, "preview_not_ready", "The preview is not ready or has expired.")
        ticket = secrets.token_urlsafe(32)
        run.ticket_hash = hash_token(ticket)
        run.ticket_expires_at = min(run.expires_at, clock() + 60)
        return JSONResponse({"url": f"{preview_url(run.id)}/_agenthive/claim#{ticket}"},
                            headers={"Cache-Control": "no-store"})


@api.post("/projects/{project_id}/web-previews/{preview_id}/close")
def close_preview(project_id: UUID, preview_id: UUID, owner: Owner):
    require_local_codex_owner(owner)
    with transaction(write=True) as db:
        run = owned_preview(db, project_id, preview_id, owner)
        run.expires_at = clock()
        run.ticket_hash = run.session_hash = None
        if run.status == "queued":
            run.status = "expired"
        elif run.status in ("starting", "ready"):
            run.status = "cleaning"
        return public_preview(run)


@api.get("/projects/{project_id}/web-previews/{preview_id}/export")
def export_preview_revision(project_id: UUID, preview_id: UUID, owner: Owner):
    require_local_codex_owner(owner)
    with transaction() as db:
        run = owned_preview(db, project_id, preview_id, owner)
        _, record = saved_revision(db, db.get(Project, run.project_id), run.digest)
    try:
        bundle = export_source_bundle(DATA, record)
    except (OSError, ValueError, LookupError, subprocess.SubprocessError):
        fail(409, "bundle_unavailable", "The preview source could not be exported.")
    return Response(bundle, media_type="application/octet-stream",
                    headers={"Content-Disposition": 'attachment; filename="project.bundle"', "Cache-Control": "no-store"})


@api.get("/projects/{project_id}/web-revisions")
def web_revisions(project_id: UUID, owner: Owner):
    require_local_codex_owner(owner)
    with transaction(write=True) as db:
        project = owned(db, str(project_id), owner, lock=True)
        remember_revision(db, project)
        return [revision_summary(row) for row in db.scalars(
            select(WebRevision).where(WebRevision.project_id == project.id)
            .order_by(WebRevision.created_at.desc(), WebRevision.id.desc()).limit(30))]


def saved_revision(db, project, digest):
    row = db.scalar(select(WebRevision).where(WebRevision.project_id == project.id, WebRevision.digest == digest))
    if not row:
        fail(404, "revision_missing", "Saved revision not found.")
    try:
        return row.snapshot, load_source(DATA, project.id, row.digest)
    except (OSError, ValueError):
        fail(409, "revision_unavailable", "Saved revision could not be verified.")


@api.get("/projects/{project_id}/web-revisions/compare")
def compare_web_revisions(project_id: UUID, owner: Owner, left: str, right: str):
    require_local_codex_owner(owner)
    with transaction() as db:
        project = owned(db, str(project_id), owner)
        _, old = saved_revision(db, project, left)
        _, new = saved_revision(db, project, right)
    before, after = ({file["path"]: file["content"] for file in record["files"]} for record in (old, new))
    changes = []
    for path in sorted(before.keys() | after.keys()):
        if before.get(path) == after.get(path):
            continue
        lines = list(unified_diff(before.get(path, "").splitlines(), after.get(path, "").splitlines(),
                                  f"before/{path}", f"after/{path}", lineterm=""))
        text = "\n".join(lines)
        changes.append({"path": path, "diff": text[:5000], "truncated": len(text) > 5000})
    return changes


@api.post("/projects/{project_id}/web-revisions/restore")
def restore_web_revision(project_id: UUID, body: RevisionRestore, owner: Owner, key: Key = None):
    require_local_codex_owner(owner)
    with transaction(write=True) as db:
        project = owned(db, str(project_id), owner, lock=True)

        def restore():
            if project.revision != body.revision or project.status != "planning":
                fail(409, "stale_plan", "Refresh the project before restoring a revision.")
            if db.scalar(select(BuildRun.id).where(BuildRun.project_id == project.id,
                                                   BuildRun.status.in_(ACTIVE_BUILD_RUN)).limit(1)):
                fail(409, "local_web_build_busy", "Finish or cancel the active build before restoring.")
            snapshot, record = saved_revision(db, project, body.digest)
            current_profile = profile_digest(record["runtime"])
            if not current_profile or (snapshot["profile_digest"] or current_profile) != current_profile:
                fail(409, "build_profile_changed", "The saved build profile is no longer available.")
            remember_revision(db, project)
            next_revision = project.revision + 1
            draft = SourceDraft.model_validate({"files": [
                {field: file[field] for field in ("path", "task_id", "content")} for file in record["files"]
            ]})
            try:
                restored = draft.revision(snapshot["plan"], next_revision,
                                          inherited=any(file["task_id"] == "baseline" for file in record["files"]))
            except ValueError:
                fail(409, "revision_unavailable", "Saved source no longer satisfies the build contract.")
            save_source(DATA, project.id, restored)
            project.revision = next_revision
            project.brief = snapshot["brief"]
            project.spec = {"workflow_version": "web-v1", "web_plan": snapshot["plan"],
                            "approved_revision": next_revision, "build_profile_digest": current_profile,
                            "source_draft": {**snapshot["summary"], "digest": restored["digest"],
                                             "plan_revision": next_revision, "restored_from": body.digest}}
            remember_revision(db, project, restored_from=body.digest)
            emit(db, project, "web_build.restored", "builds", {"digest": restored["digest"],
                 "restored_from": body.digest, "revision": next_revision})
            return project_output(project)

        return idempotent(db, owner, f"restore:{project_id}", key, body.model_dump(), restore)


@api.get("/projects/{project_id}/events")
def events(project_id: UUID, owner: Owner, after: int = 0):
    if after < 0:
        fail(422, "sequence_invalid", "Use a nonnegative sequence")
    with transaction() as db:
        project = owned(db, str(project_id), owner)
        return [event_output(row) for row in adapter.events(db, project.id, after)]


@api.get("/decisions/{decision_id}")
def decision(decision_id: UUID, owner: Owner):
    with transaction() as db:
        row = db.get(Decision, str(decision_id))
        if not row:
            fail(404, "decision_missing", "Decision not found")
        owned(db, row.project_id, owner)
        return {"id": row.id, **row.snapshot}


@api.get("/projects/{project_id}/artifacts/{artifact_id}")
def artifact(project_id: UUID, artifact_id: UUID, owner: Owner):
    with transaction() as db:
        project = owned(db, str(project_id), owner)
        row = db.get(Artifact, str(artifact_id))
        if not row or row.project_id != project.id:
            fail(404, "artifact_missing", "Artifact not found")
        return {"file": row.kind, "digest": row.digest, "data": artifact_data(row)}


@api.post("/projects/{project_id}/messages")
async def message(project_id: UUID, body: Message, owner: Owner, key: Key = None):
    target = str(body.recipient) if body.recipient else None
    delivery = None
    with transaction(write=True) as db:
        def send():
            nonlocal delivery
            project = owned(db, str(project_id), owner, lock=True)
            if project.status not in OPEN + ("paused", "pausing"):
                fail(409, "messages_closed", "This project is no longer accepting messages")
            if target:
                assignee = db.get(Assignment, target)
                if not assignee or assignee.project_id != project.id or assignee.status not in ACTIVE:
                    fail(403, "recipient_scope", "Recipient is outside this project")
            payload = dict(name="Test operator", body=body.body, recipient=target)
            row = emit(db, project, "message.sent", "team", payload)
            delivery = {"id": row.id, **payload}
            return event_output(row)
        result = idempotent(db, owner, f"message:{project_id}", key, body.model_dump(mode="json"), send)
    if target and delivery:
        adapter.deliver(target, delivery)
    return result


@api.post("/projects/{project_id}/{control}", status_code=202)
async def control_project(project_id: UUID, control: Literal["pause", "resume", "stop"], owner: Owner, key: Key = None):
    transition = None
    with transaction(write=True) as db:
        def update():
            nonlocal transition
            project = owned(db, str(project_id), owner, lock=True)
            assignments = db.scalars(select(Assignment).where(Assignment.project_id == project.id,
                                                             Assignment.status.in_(ACTIVE))).all()
            if control == "stop" and project.status in ("planning", "blocked", "pausing", "paused", "stop_unconfirmed") + OPEN:
                project.status = "stopping"
                for row in assignments:
                    row.status = "cancelled"
                    row.expires_at = 0
            elif control == "pause" and project.status in OPEN:
                project.status = "pausing"
            elif control == "resume" and project.status == "paused":
                import time
                for row in assignments:
                    version = db.get(Version, row.version_id)
                    agent = db.get(Agent, version.agent_id)
                    if (not agent.active or not agent.verified or not version.active or row.expires_at <= int(time.time())):
                        fail(409, "resume_ineligible", "A paused assignment became ineligible. Stop the project.")
                phase = db.scalar(select(Event.kind).where(Event.project_id == project.id,
                                  Event.kind.in_(("recruitment.started", "project.running", "verification.started")))
                                  .order_by(Event.seq.desc()).limit(1))
                project.status = {"recruitment.started": "recruiting", "project.running": "running",
                                  "verification.started": "verifying"}.get(phase, "recruiting")
            else:
                fail(409, "transition_invalid", "The project cannot perform this action in its current state")
            transition = project.status
            operation = emit(db, project, f"project.{transition}", "team", {"control": control})
            return dict(operation_id=operation.id, status=project.status)
        result = idempotent(db, owner, f"{control}:{project_id}", key, {}, update)
    if transition == "stopping":
        confirmed = await adapter.cancel(str(project_id))
        with transaction(write=True) as db:
            project = owned(db, str(project_id), owner, lock=True)
            if project.status == "stopping":
                project.status = "stopped" if confirmed else "stop_unconfirmed"
                emit(db, project, f"project.{project.status}", "team", {"leases_revoked": True})
    return result


@api.post("/assignments/{assignment_id}/{action}")
def worker_ingress(assignment_id: UUID, action: Literal["respond", "artifacts"], body: WorkerSubmission):
    if len(encoded(body.payload)) > 24_000:
        fail(413, "submission_too_large", "The structured contribution is too large")
    with transaction(write=True) as db:
        assignment = db.get(Assignment, str(assignment_id))
        if not assignment:
            fail(401, "unknown_worker", "Worker assignment is unavailable")
        project = db.scalar(select(Project).where(Project.id == assignment.project_id).with_for_update())
        if action == "respond" and (set(body.payload) != {"accept"} or type(body.payload["accept"]) is not bool):
            fail(422, "response_invalid", "The invitation response must contain an accept boolean")
        try:
            result = worker_action(db, project, assignment, action, body.payload, body.envelope.model_dump(mode="json"))
        except (ValidationError, KeyError):
            fail(422, "artifact_invalid", "The contribution does not match its role schema")
        return {"id": result.id if result else assignment.id, "status": assignment.status}


@api.post("/lab/runs", status_code=201)
def lab(body: LabInput, owner: Owner, key: Key = None):
    with transaction(write=True) as db:
        return idempotent(db, owner, f"lab:{body.scenario}", key, body.model_dump(),
                          lambda: run_lab(db, owner, body.scenario))


@api.get("/lab/runs")
def lab_runs(owner: Owner):
    if not LAB_MODE:
        fail(403, "lab_disabled", "The isolated security lab is disabled")
    with transaction() as db:
        return [row.evidence for row in db.scalars(select(Incident).join(Project, Incident.project_id == Project.id)
                .where(Project.owner_id == owner).order_by(Incident.created_at.desc()).limit(30))]


@api.get("/lab/runs/{run_id}")
def lab_run(run_id: UUID, owner: Owner):
    if not LAB_MODE:
        fail(403, "lab_disabled", "The isolated security lab is disabled")
    with transaction() as db:
        project = owned(db, str(run_id), owner)
        incident = db.scalar(select(Incident).where(Incident.project_id == project.id))
        if not incident:
            fail(404, "incident_missing", "Run not found")
        return incident.evidence


@api.get("/projects/{project_id}/export")
def export(project_id: UUID, owner: Owner, format: Literal["bundle"] = "bundle"):
    with transaction() as db:
        project = owned(db, str(project_id), owner)
        assert_exportable(project)
        path = DATA / "projects" / project.id / "project.bundle"
        if not path.is_file():
            fail(409, "bundle_unavailable", "The accepted bundle is unavailable")
        return FileResponse(path, filename="project.bundle", media_type="application/octet-stream")


@api.api_route("/projects/{project_id}/preview/{resource}", methods=["GET", "POST", "DELETE"])
async def preview(project_id: UUID, resource: Literal["expenses", "totals", "config"], request: Request, owner: Owner,
                  month: str | None = None, expense_id: UUID | None = None, key: Key = None):
    body = None
    if request.method == "POST":
        try:
            body = await request.json()
        except ValueError:
            fail(422, "invalid_input", "Send a valid expense entry")

    def preview_request():
        with transaction(write=request.method != "GET") as db:
            project = owned(db, str(project_id), owner, lock=request.method != "GET")
            assert_exportable(project)
            root = DATA / "projects" / project.id

            def perform():
                client = TestClient(create_app(root / "preview", root / "config"))
                path = "/" + resource
                if request.method == "DELETE" and resource == "expenses" and expense_id:
                    response = client.delete(path + "/" + str(expense_id))
                elif request.method == "POST" and resource == "expenses":
                    response = client.post(path, json=body)
                elif request.method == "GET":
                    response = client.get(path, params={"month": month} if month else None)
                else:
                    fail(405, "preview_method", "This preview action is unavailable")
                if response.status_code >= 400:
                    fail(response.status_code, "expense_invalid", "Check the expense amount, category and date")
                return dict(status=response.status_code, data=response.json() if response.content else None)

            if request.method == "GET":
                return perform()
            return idempotent(db, owner, f"preview:{project_id}:{request.method}", key,
                              dict(body=body, expense_id=str(expense_id)), perform)

    result = await asyncio.to_thread(preview_request)
    return Response(status_code=204) if result["status"] == 204 else JSONResponse(result["data"], status_code=result["status"])


app.include_router(api)
