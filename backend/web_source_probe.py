"""Run a local, isolated HTTP smoke test of a saved source draft."""

import argparse
import asyncio
import sys
from uuid import UUID, uuid4

from .codex_broker import IMAGE, DockerError, docker, provision
from .config import DATA
from .verification import encoded
from .web_source import SourceDraft, load_source

UPLOAD = """
import json, pathlib, sys
for item in json.load(sys.stdin):
    path = pathlib.Path('/workspace') / item['path']
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(item['content'], encoding='utf-8')
"""

PROBE = """
import sys, time, urllib.error, urllib.request
for _ in range(20):
    try:
        with urllib.request.urlopen(sys.argv[1], timeout=1) as response:
            if response.status == 200:
                sys.exit(0)
    except (OSError, urllib.error.URLError):
        time.sleep(.4)
sys.exit(1)
"""


async def cleanup(label):
    for listing, removal in [(("ps", "-aq"), ("rm", "-f")), (("network", "ls", "-q"), ("network", "rm"))]:
        ids = (await docker(*listing, "--filter", "label=" + label)).decode().split()
        if ids:
            await docker(*removal, *ids)


async def probe(record, image=IMAGE):
    name = "agenthive-web-" + uuid4().hex
    label = "agenthive.web-probe=" + name
    flags = [
        "--label", label, "--network", name, "--user", "1000:1000",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--read-only", "--pids-limit", "64", "--memory", "256m", "--memory-swap", "256m",
        "--cpus", "1", "--log-driver", "none", "--tmpfs", "/tmp:rw,nosuid,nodev,size=16m",
        "--tmpfs", "/workspace:rw,nosuid,nodev,size=8m,uid=1000,gid=1000",
    ]
    try:
        await provision("network", "create", "--internal", "--label", label, name)
        app = name + "-app"
        await provision("create", "--name", app, *flags, image, "sleep", "90")
        await docker("start", app)
        await docker("exec", "-i", app, "python3", "-I", "-c", UPLOAD, data=encoded(record["files"]))
        if record["runtime"] == "static":
            command = ["python3", "-I", "-m", "http.server", "8080", "--directory", "/workspace"]
            path = "/"
        else:
            command = ["python3", "-E", "-B", "/workspace/app.py"]
            path = "/health"
        await docker("exec", "-d", app, *command)
        checker = name + "-check"
        await provision("create", "--name", checker, *flags, image, "python3", "-I", "-c", PROBE,
                        f"http://{app}:8080{path}")
        await docker("start", "-a", checker, timeout=30)
        status = await docker("inspect", "--format", "{{.State.ExitCode}}", checker)
        if status.strip() != b"0":
            raise DockerError("The app did not pass the HTTP readiness check.")
    finally:
        await cleanup(label)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id", type=UUID)
    parser.add_argument("digest")
    args = parser.parse_args()
    try:
        record = load_source(DATA, str(args.project_id), args.digest)
        tasks = [{"id": file["task_id"]} for file in record["files"]]
        files = [{key: file[key] for key in ("path", "task_id", "content")} for file in record["files"]]
        draft = SourceDraft.model_validate({"files": files})
        if draft.revision({"runtime": record["runtime"], "tasks": tasks}, record["plan_revision"]) != record:
            raise ValueError("Source draft manifest does not match its files")
        asyncio.run(probe(record))
    except FileNotFoundError:
        print("Docker or the source draft is unavailable.", file=sys.stderr)
        return 1
    except (DockerError, TimeoutError, ValueError, KeyError) as error:
        print(f"Source probe failed ({type(error).__name__}).", file=sys.stderr)
        return 1
    print(f"HTTP readiness passed for {args.digest}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
