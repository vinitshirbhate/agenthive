"""Single-user Docker Desktop broker. Start with python -m backend.codex_broker."""
import asyncio
import contextlib
import hashlib
import json
import os
import shutil
import socket
import urllib.request
from uuid import UUID

from sqlalchemy import select

from .coding_pilot import ACTIVE, HEARTBEAT, transition
from .config import CODEX_MODEL, CODEX_PILOT, DATA
from .db import Project, transaction

IMAGE = "agenthive-codex:pilot"
TASK = ("Implement app.py for this expense tracker: a Python standard-library HTTP server on "
        "0.0.0.0:8080. GET /health must return HTTP 200 and JSON {\"status\":\"ok\"}. "
        "Use only the Python standard library. Run a local syntax or unit check before finishing.")
LIMIT = 128 * 1024


class DockerError(Exception):
    def __init__(self, message, exit_code=None):
        super().__init__(message)
        self.exit_code = exit_code


async def docker(*args, data=None, timeout=45, limit=LIMIT, on_line=None):
    proc = await asyncio.create_subprocess_exec(
        "docker", *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL)
    try:
        async with asyncio.timeout(timeout):
            if data:
                proc.stdin.write(data)
                await proc.stdin.drain()
            proc.stdin.close()
            buf = bytearray()
            pending = bytearray()
            while chunk := await proc.stdout.read(8192):
                buf.extend(chunk)
                if len(buf) > limit:
                    raise DockerError("Sandbox output exceeded the limit.")
                if on_line:
                    pending.extend(chunk)
                    while b"\n" in pending:
                        line, _, pending = pending.partition(b"\n")
                        on_line(line)
            if await proc.wait():
                raise DockerError(f"Docker {args[0]} failed.", proc.returncode)
            return bytes(buf)
    finally:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()


async def provision(*args):
    # Stop may arrive while Docker is creating a resource. Finish that bounded
    # call before enumerating labels, so cleanup cannot race its creation.
    operation = asyncio.create_task(docker(*args))
    try:
        return await asyncio.shield(operation)
    except asyncio.CancelledError:
        await asyncio.gather(operation, return_exceptions=True)
        raise


class Attempt:
    def __init__(self, project_id, job_id, image):
        self.project = project_id
        self.job = str(UUID(job_id))
        self.name = "agenthive-" + self.job
        self.label = "agenthive.pilot=" + self.job
        self.image = image

    async def cleanup(self):
        for listing, removal in [(("ps", "-aq"), ("rm", "-f")), (("network", "ls", "-q"), ("network", "rm"))]:
            ids = (await docker(*listing, "--filter", "label=" + self.label)).decode().split()
            if ids:
                await docker(*removal, *ids)

    def flags(self, name, network):
        return ["--name", self.name + "-" + name, "--label", self.label, "--network", network,
                "--user", "1000:1000", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "--read-only", "--pids-limit", "100", "--memory", "512m", "--memory-swap", "512m",
                "--cpus", "1", "--log-driver", "none", "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m",
                "--tmpfs", "/workspace:rw,nosuid,nodev,size=32m,uid=1000,gid=1000"]

    def progress(self, body):
        if not transition(self.project, self.job, {"running"}, "running", body):
            raise asyncio.CancelledError

    async def execute(self):
        net = self.name
        await provision("network", "create", "--internal", "--label", self.label, net)
        gateway = self.name + "-gateway"
        await provision("run", "-d", *self.flags("gateway", net), "--network-alias", "model",
                     "-e", "PILOT_MODEL=" + CODEX_MODEL, self.image, "python3", "/opt/agenthive/gateway.py")
        await docker("network", "connect", "bridge", gateway)
        worker = self.name + "-worker"
        await provision("run", "-d", *self.flags("worker", net), "-e", "HOME=/tmp",
                     "-e", "CODEX_HOME=/tmp/codex", self.image, "sleep", "900")
        self.progress("Codex is writing and checking app.py using local Ollama.")
        # A fixed provider avoids loading the operator's Codex config or credentials.
        reported = set()

        def record_activity(line):
            try:
                event = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                return
            if not isinstance(event, dict) or event.get("type") != "item.completed":
                return
            item = event.get("item")
            if not isinstance(item, dict):
                return
            kind = item.get("type")
            messages = {"file_change": "Codex reported a workspace file edit.",
                        "command_execution": "Codex finished a sandbox command."}
            if isinstance(kind, str) and kind in messages and kind not in reported:
                reported.add(kind)
                self.progress(messages[kind])

        await docker("exec", "-i", worker, "codex", "exec", "--skip-git-repo-check",
                     "--sandbox", "workspace-write", "--json", "-m", CODEX_MODEL,
                     "-c", 'model_provider="local_pilot"', "-c", 'model_providers.local_pilot.name="Ollama"',
                     "-c", 'model_providers.local_pilot.base_url="http://model:8080/v1"',
                     "-c", 'model_providers.local_pilot.wire_api="responses"', "-",
                     data=TASK.encode(), timeout=600, limit=512*1024, on_line=record_activity)
        # Read just one bounded regular file; never unpack a worker-controlled archive.
        reader = ("import os,stat; f=os.open('/workspace/app.py',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK); "
                  "s=os.fstat(f); assert stat.S_ISREG(s.st_mode) and 0<s.st_size<=32768; "
                  "os.write(1,os.read(f,32768))")
        source = await docker("exec", worker, "python3", "-I", "-c", reader, limit=32768)
        code = source.decode("utf8")
        await docker("rm", "-f", worker, gateway)
        self.progress("Collected app.py. An independent client is checking GET /health.")
        app = self.name + "-app"
        await provision("run", "-d", *self.flags("app", net), "--network-alias", "candidate",
                     self.image, "sleep", "120")
        await docker("exec", "-i", app, "python3", "-I", "-c",
                     "import sys,pathlib;pathlib.Path('/workspace/app.py').write_bytes(sys.stdin.buffer.read())",
                     data=source)
        await docker("exec", "-d", app, "python3", "-I", "/workspace/app.py")
        await provision("create", *self.flags("verifier", net), self.image, "python3", "-I", "/opt/agenthive/check.py")
        await docker("start", "-a", self.name + "-verifier")
        exit_code = await docker("inspect", "--format", "{{.State.ExitCode}}", self.name + "-verifier")
        if exit_code.strip() != b"0":
            raise DockerError("Independent GET /health verification failed.")
        return {"file":"app.py", "code":code, "digest":hashlib.sha256(source).hexdigest()}


def jobs():
    with transaction() as db:
        rows = db.execute(select(Project.id, Project.spec).where(Project.lab.is_(False), Project.status=="delivered"))
        return [(pid,spec["coding_pilot"]) for pid,spec in rows
                if spec.get("coding_pilot", {}).get("state") in ACTIVE]


async def run_attempt(attempt):
    state, body, result = "failed", "Coding or verification failed. No project credit changed.", {}
    task = asyncio.create_task(attempt.execute())
    try:
        async with asyncio.timeout(720):
            while not task.done():
                await asyncio.wait({task}, timeout=.5)
                if not any(pid==attempt.project and job["id"]==attempt.job and job["state"]=="running"
                           for pid,job in jobs()):
                    break
            if task.done() and not task.cancelled():
                result = task.result()
                state, body = "passed", "Independent GET /health check passed for app.py."
    except DockerError as error:
        body = f"{error} Check the worker image, model connectivity and endpoint response. No credit changed."
    except (OSError, ValueError, TimeoutError) as error:
        body = f"Sandbox attempt failed ({type(error).__name__}). No project credit changed."
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        try:
            await attempt.cleanup()
        except (DockerError, OSError, TimeoutError):
            transition(attempt.project, attempt.job, ACTIVE, "stop_unconfirmed", "Docker cleanup is unconfirmed.")
            return
        if not transition(attempt.project, attempt.job, {"running"}, state, body, **result):
            transition(attempt.project, attempt.job, {"stopping"}, "stopped", "Sandbox cleanup confirmed.")


async def main():
    if not CODEX_PILOT:
        raise SystemExit("Set ENABLE_CODEX_PILOT=true in the local lab environment.")
    if not shutil.which("docker"):
        raise SystemExit("Install and start Docker Desktop with Linux containers.")
    # An OS-held loopback port gives crash-safe exclusive ownership to one local broker.
    with socket.socket() as lock:
        if os.name == "nt":
            lock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        lock.bind(("127.0.0.1", 47719))
        image = (await docker("image","inspect","--format","{{.Id}}",IMAGE)).decode().strip()
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as response:
            available = {m.get("name") for m in json.load(response).get("models", [])}
        if CODEX_MODEL not in available:
            raise SystemExit(f"Install the selected model in Ollama: {CODEX_MODEL}")
        print("Codex broker ready. Model:", CODEX_MODEL, flush=True)
        try:
            while True:
                HEARTBEAT.touch()
                for pid,job in jobs():
                    attempt = Attempt(pid, job["id"], image)
                    if job["state"] == "queued":
                        if transition(pid, job["id"], {"queued"}, "running", "Starting isolated coding assignment."):
                            await run_attempt(attempt)
                    else:
                        # Recover containers from a previous broker before accepting another outcome.
                        await attempt.cleanup()
                        stopping = job["state"] in {"stopping","stop_unconfirmed"}
                        transition(pid,job["id"],ACTIVE,"stopped" if stopping else "failed",
                                   "Recovered and removed the interrupted coding sandbox.")
                await asyncio.sleep(.5)
        finally:
            HEARTBEAT.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (DockerError, OSError, TimeoutError) as error:
        raise SystemExit(f"Broker unavailable: {error} Check Docker Desktop and build {IMAGE}.")
