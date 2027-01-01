"""Persistent local build queue and its single-host worker."""

import asyncio
import logging
import os
from contextlib import contextmanager

from sqlalchemy import select

from .build_profiles import BUILD_PROFILES, profile_digest
from .config import DATA, LOCAL_BROWSER_CHECKS, LOCAL_WEB_BUILD
from .db import BuildRun, Project, SwarmRun, transaction
from .sandboxes import DockerSandbox, SandboxError, sbx_checked
from .services import emit
from .web_build import FunctionalCheckError, build_web_source
from .web_source import load_source, save_source
from .web_swarm import build_swarm
from .web_history import remember_revision

ACTIVE = ("queued", "running", "cleaning")
logger = logging.getLogger(__name__)


def public_run(run, swarm=None):
    result = {key: getattr(run, key) for key in (
        "id", "revision", "status", "stage", "cancel_requested", "message", "source_digest", "verification"
    )}
    if swarm:
        result["tasks"] = swarm.tasks
    return result


def plan_error(project, revision, expected=None):
    if (project.status != "planning" or project.revision != revision
            or project.spec.get("approved_revision") != revision):
        return "approval_required", "Approve the current plan before running a build"
    plan = project.spec.get("web_plan")
    current = profile_digest(plan["runtime"]) if plan else None
    if not current:
        return "build_runtime_unsupported", "The approved runtime has no configured sandbox build profile"
    if not LOCAL_BROWSER_CHECKS and any(case["kind"] == "browser" for case in plan.get("acceptance", [])):
        return "browser_checks_disabled", "Enable local browser checks or generate a plan with HTTP checks."
    for pinned in (expected, project.spec.get("build_profile_digest")):
        if pinned and pinned != current:
            return "build_profile_changed", "The build profile changed. Generate a new plan and approve it."
    return None


def transition(db, project, run, status, stage=None, message=None):
    run.status, run.stage, run.message = status, stage, message
    if status in ("failed", "cancelled") and (swarm := db.get(SwarmRun, run.id)):
        swarm.tasks = {task_id: (
            {**task, "status": "cancelled" if status == "cancelled" else "interrupted",
             "message": message} if task["status"] in ("running", "waiting") else task
        ) for task_id, task in swarm.tasks.items()}
    emit(db, project, "web_build." + (stage or status), "builds",
         {"revision": run.revision, "run_id": run.id, "reason": message, "digest": run.source_digest})


def sandbox_names(run_id):
    name = "agenthive-build-" + run_id.replace("-", "")
    return name + "-code", name + "-check"


def swarm_names(run_id):
    prefix = sandbox_names(run_id)[0].removesuffix("-code")
    return tuple(f"{prefix}-task-{index}" for index in range(10))


async def cleanup(run_id):
    managed = set(sandbox_names(run_id) + swarm_names(run_id))
    names = await sbx_checked("ls", "--quiet")
    for name in managed.intersection(names.splitlines()):
        await DockerSandbox(name).destroy()
    names = await sbx_checked("ls", "--quiet")
    if managed.intersection(names.splitlines()):
        raise SandboxError("Could not confirm sandbox removal")


async def finish_cleanup(run_id):
    try:
        await cleanup(run_id)
    except (SandboxError, OSError, TimeoutError):
        logger.warning("Build %s still needs Docker sandbox cleanup", run_id)
        return
    with transaction(write=True) as db:
        run = db.get(BuildRun, run_id)
        project = db.get(Project, run.project_id)
        outcome = "cancelled" if run.cancel_requested else "failed"
        message = "Build cancelled and its sandboxes removed." if run.cancel_requested else run.message
        transition(db, project, run, outcome, message=message)


async def work_once():
    with transaction(write=True) as db:
        run = db.scalar(select(BuildRun).where(BuildRun.status.in_(("running", "cleaning")))
                        .order_by(BuildRun.created_at, BuildRun.id).limit(1))
        recover = run is not None
        if not recover:
            run = db.scalar(select(BuildRun).where(BuildRun.status == "queued")
                            .order_by(BuildRun.created_at, BuildRun.id).limit(1))
        if run is None:
            return False
        run_id = run.id
        is_swarm = db.get(SwarmRun, run_id) is not None
        project = db.get(Project, run.project_id)
        if recover:
            if run.status == "running":
                transition(db, project, run, "cleaning", message="The worker restarted. Retry after sandbox cleanup.")
        else:
            error = plan_error(project, run.revision, run.profile_digest)
            if error:
                transition(db, project, run, "failed", message=error[1])
                return True
            transition(db, project, run, "running", "provisioning")
            brief, plan, revision = project.brief, project.spec["web_plan"], run.revision
            base_record = None
            if base_digest := project.spec.get("base_source_digest"):
                try:
                    base_record = load_source(DATA, project.id, base_digest)
                    if base_record["runtime"] != plan["runtime"]:
                        raise ValueError("The saved base uses another runtime.")
                except (OSError, LookupError, ValueError):
                    transition(db, project, run, "failed", message="The saved base revision failed validation.")
                    return True

    if recover:
        await finish_cleanup(run_id)
        return True

    def stage(name):
        with transaction(write=True) as db:
            run = db.get(BuildRun, run_id)
            if run.stage != name and not run.cancel_requested:
                transition(db, db.get(Project, run.project_id), run, "running", name)

    def record_task(task_id, status, **details):
        with transaction(write=True) as db:
            run = db.get(BuildRun, run_id)
            swarm = db.get(SwarmRun, run_id)
            if run.cancel_requested:
                return
            swarm.tasks = {**swarm.tasks, task_id: {**swarm.tasks[task_id], **details, "status": status}}
            emit(db, db.get(Project, run.project_id), "web_build.task_" + status, "builds", {
                "run_id": run_id, "task_id": task_id, "file": swarm.tasks[task_id]["title"],
                "name": details.get("agent", {}).get("name"), "revision": run.revision,
            })

    async def monitor(task):
        while not task.done():
            await asyncio.wait({task}, timeout=1)
            with transaction() as db:
                if db.get(BuildRun, run_id).cancel_requested:
                    task.cancel()
                    break
        return await task

    verification = None

    def remember_report(report):
        nonlocal verification
        verification = report

    options = {"on_verification": remember_report} if plan.get("acceptance") else {}
    if base_record:
        options["base_record"] = base_record
    if is_swarm:
        names = dict(zip((task["id"] for task in plan["tasks"]), swarm_names(run_id)))
        names["__verifier__"] = sandbox_names(run_id)[1]
        build = build_swarm(brief, plan, revision, project.id, names, stage, record_task, **options)
    else:
        build = build_web_source(brief, plan, revision, stage, names=sandbox_names(run_id), **options)
    task = asyncio.create_task(build)
    try:
        record = await monitor(task)
        if plan.get("acceptance") and (not verification or not verification["passed"] or verification["digest"] != record["digest"]
                        or verification["revision"] != revision):
            raise SandboxError("The build did not return a matching functional test report.")
        with transaction(write=True) as db:
            run = db.get(BuildRun, run_id)
            project = db.get(Project, run.project_id)
            error = plan_error(project, revision, run.profile_digest)
            if run.cancel_requested:
                transition(db, project, run, "cancelled", message="Build cancelled.")
            elif error:
                transition(db, project, run, "failed", message=error[1])
            else:
                save_source(DATA, project.id, record)
                summary = {key: record[key] for key in ("runtime", "entry", "plan_revision", "digest")}
                summary["files"] = [{key: f[key] for key in ("path", "task_id", "sha256")} for f in record["files"]]
                summary["startup_checked"] = True
                if verification:
                    summary["functional_checked"] = True
                    run.verification = verification
                summary["check_kind"] = "http" if BUILD_PROFILES[plan["runtime"]].health else "command_exit"
                remember_revision(db, project)
                project.spec = {**project.spec, "source_draft": summary}
                remember_revision(db, project)
                run.source_digest = record["digest"]
                transition(db, project, run, "succeeded", "functional_checked" if verification else "startup_checked")
    except FunctionalCheckError as error:
        # The independent sandbox has already closed before this exception leaves it.
        with transaction(write=True) as db:
            run = db.get(BuildRun, run_id)
            project = db.get(Project, run.project_id)
            if run.cancel_requested:
                transition(db, project, run, "cancelled", message="Build cancelled.")
            else:
                save_source(DATA, project.id, error.record)
                run.verification = error.report
                transition(db, project, run, "failed", message=str(error))
    except asyncio.CancelledError:
        shutting_down = asyncio.current_task().cancelling() > 0
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        with transaction(write=True) as db:
            run = db.get(BuildRun, run_id)
            transition(db, db.get(Project, run.project_id), run, "cleaning",
                       message="The worker stopped before this build finished.")
        await finish_cleanup(run_id)
        if shutting_down:
            raise
    except Exception as error:
        logger.warning("Build %s stopped: %s", run_id, type(error).__name__)
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        with transaction(write=True) as db:
            run = db.get(BuildRun, run_id)
            message = str(error) if isinstance(error, SandboxError) else "The local build stopped before it finished."
            transition(db, db.get(Project, run.project_id), run, "cleaning", message=message)
        await finish_cleanup(run_id)
    return True


@contextmanager
def worker_lock(filename="build-worker.lock"):
    DATA.mkdir(parents=True, exist_ok=True)
    # A process lock releases on exit, including a hard stop. The database
    # retains the running row and the next worker reconciles its sandboxes.
    with (DATA / filename).open("a+b") as handle:
        handle.seek(0)
        if handle.read(1) == b"":
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


async def serve():
    while True:
        await work_once()
        await asyncio.sleep(1)


if __name__ == "__main__":
    if not LOCAL_WEB_BUILD:
        raise SystemExit("Enable local web builds before starting the build worker.")
    with worker_lock():
        try:
            asyncio.run(serve())
        except KeyboardInterrupt:
            pass
