"""Persistent local build queue and its single-host worker."""

import asyncio
import logging
import os
from contextlib import contextmanager

from sqlalchemy import select

from .build_profiles import BUILD_PROFILES, profile_digest
from .config import DATA, LOCAL_WEB_BUILD
from .db import BuildRun, Project, transaction
from .sandboxes import DockerSandbox, SandboxError, sbx_checked
from .services import emit
from .web_build import build_web_source
from .web_source import save_source

ACTIVE = ("queued", "running", "cleaning")
logger = logging.getLogger(__name__)


def public_run(run):
    return {key: getattr(run, key) for key in (
        "id", "revision", "status", "stage", "cancel_requested", "message", "source_digest"
    )}


def plan_error(project, revision, expected=None):
    if (project.status != "planning" or project.revision != revision
            or project.spec.get("approved_revision") != revision):
        return "approval_required", "Approve the current plan before running a build"
    plan = project.spec.get("web_plan")
    current = profile_digest(plan["runtime"]) if plan else None
    if not current:
        return "build_runtime_unsupported", "The approved runtime has no configured sandbox build profile"
    for pinned in (expected, project.spec.get("build_profile_digest")):
        if pinned and pinned != current:
            return "build_profile_changed", "The build profile changed. Generate a new plan and approve it."
    return None


def transition(db, project, run, status, stage=None, message=None):
    run.status, run.stage, run.message = status, stage, message
    emit(db, project, "web_build." + (stage or status), "builds",
         {"revision": run.revision, "run_id": run.id, "reason": message, "digest": run.source_digest})


def sandbox_names(run_id):
    name = "agenthive-build-" + run_id.replace("-", "")
    return name + "-code", name + "-check"


async def cleanup(run_id):
    names = await sbx_checked("ls", "--quiet")
    for name in sandbox_names(run_id):
        if name in names.splitlines():
            await DockerSandbox(name).destroy()
    names = await sbx_checked("ls", "--quiet")
    if any(name in names.splitlines() for name in sandbox_names(run_id)):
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

    if recover:
        await finish_cleanup(run_id)
        return True

    def stage(name):
        with transaction(write=True) as db:
            run = db.get(BuildRun, run_id)
            if run.stage != name and not run.cancel_requested:
                transition(db, db.get(Project, run.project_id), run, "running", name)

    async def monitor(task):
        while not task.done():
            await asyncio.wait({task}, timeout=1)
            with transaction() as db:
                if db.get(BuildRun, run_id).cancel_requested:
                    task.cancel()
                    break
        return await task

    task = asyncio.create_task(build_web_source(brief, plan, revision, stage, names=sandbox_names(run_id)))
    try:
        record = await monitor(task)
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
                summary["check_kind"] = "http" if BUILD_PROFILES[plan["runtime"]].health else "command_exit"
                project.spec = {**project.spec, "source_draft": summary}
                run.source_digest = record["digest"]
                transition(db, project, run, "succeeded", "startup_checked")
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
def worker_lock():
    DATA.mkdir(parents=True, exist_ok=True)
    # A process lock releases on exit, including a hard stop. The database
    # retains the running row and the next worker reconciles its sandboxes.
    with (DATA / "build-worker.lock").open("a+b") as handle:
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
