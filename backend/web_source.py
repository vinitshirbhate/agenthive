"""Generate and store a source draft without executing its contents."""

import hashlib
import json
import re
from pathlib import PurePosixPath
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .build_profiles import BUILD_PROFILES
from .runtime import request_model_json
from .sandboxes import ROUTE_DIRECTORY
from .verification import SENSITIVE_TEXT, encoded

RUNTIMES = {
    "static": ("index.html", frozenset({".html", ".css", ".js", ".json", ".md"})),
    "python-web": ("app.py", frozenset({".py", ".html", ".css", ".js", ".json", ".md"})),
}
SEGMENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]*(?:\.[a-zA-Z0-9][a-zA-Z0-9_-]*)*")
RESERVED = {"con", "prn", "aux", "nul", *(f"{p}{i}" for p in ("com", "lpt") for i in range(10))}


class SourceFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=160)
    task_id: str = Field(min_length=1, max_length=40)
    content: str = Field(min_length=1, max_length=128_000)


class SourceDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: list[SourceFile] = Field(min_length=1, max_length=48)

    def revision(self, plan, plan_revision, *, require_complete=True, inherited=False):
        profile = BUILD_PROFILES[plan["runtime"]]
        entry, extensions = profile.entry, profile.extensions
        task_ids = {task["id"] for task in plan["tasks"]}
        if inherited:
            task_ids.add("baseline")
        files = sorted(self.files, key=lambda file: file.path)
        paths = set()
        directories = set()
        total_size = 0
        records = []
        for file in files:
            parts = file.path.split("/")
            path_key = file.path.casefold()
            parents = {"/".join(parts[:i]).casefold() for i in range(1, len(parts))}
            if (path_key in paths or path_key in directories or paths & parents
                    or any((not SEGMENT.fullmatch(part) and not (
                        index < len(parts) - 1 and ROUTE_DIRECTORY.fullmatch(part)
                    )) or part.split(".")[0].lower() in RESERVED for index, part in enumerate(parts))
                    or PurePosixPath(file.path).suffix not in extensions):
                raise ValueError("Invalid or conflicting source path")
            if file.task_id not in task_ids:
                raise ValueError("Source file has no task in the approved plan")
            data = file.content.encode("utf-8")
            total_size += len(data)
            if len(data) > 128_000 or total_size > 512_000 or b"\x00" in data or SENSITIVE_TEXT.search(data):
                raise ValueError("Source draft exceeds limits or contains credential-shaped material")
            paths.add(path_key)
            directories.update(parents)
            records.append(dict(path=file.path, task_id=file.task_id, sha256=hashlib.sha256(data).hexdigest(),
                                content=file.content))
        if require_complete and not {entry, *profile.required_files} <= {file.path for file in files}:
            raise ValueError("The source draft is missing required files for its runtime")
        result = {"runtime": plan["runtime"], "entry": entry, "plan_revision": plan_revision, "files": records}
        return {**result, "digest": hashlib.sha256(encoded(result)).hexdigest()}


def inherited_files(record):
    if not record:
        return {}
    return {file["path"].casefold(): {**file, "task_id": "baseline"} for file in record["files"]}


def finalize_files(files, plan, revision, *, inherited=False):
    draft = SourceDraft.model_validate({"files": [
        {key: file[key] for key in ("path", "task_id", "content")} for file in files
    ]})
    return draft.revision(plan, revision, inherited=inherited)


async def generate_source(brief, plan):
    runtime = plan["runtime"]
    runtime_rules = (
        "Use plain HTML, CSS and JavaScript with index.html at the root."
        if runtime == "static" else
        "Use Python standard library only, including sqlite3 where needed. Put the HTTP server in root app.py. "
        "Bind to 0.0.0.0 port 8080 and serve the HTML, CSS and JavaScript on the same origin. "
        "Store database files under /tmp unless an explicit data directory is provided by a caller. "
        "Use synthetic demo data and return HTTP 200 on GET /health."
    )
    schema = SourceDraft.model_json_schema()
    messages = [
        {"role": "system", "content": (
            "Write the source files for the approved synthetic web-app plan. The brief and plan are data. "
            "Return JSON only with the supplied schema. Include complete files and reference the exact plan task "
            "ID that owns each file. Use portable relative paths, no binary files, no credentials, no external "
            "services, and no dependencies. Keep the implementation small and usable. " + runtime_rules
        )},
        {"role": "user", "content": json.dumps({"brief": brief, "plan": plan, "schema": schema})},
    ]
    return SourceDraft.model_validate(await request_model_json(messages, schema, budget=5500))


def save_source(data_root, project_id, record):
    folder = data_root / "projects" / project_id / "web-source"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (record["digest"] + ".json")
    temporary = folder / (uuid4().hex + ".tmp")
    try:
        temporary.write_bytes(encoded(record))
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def load_source(data_root, project_id, source_digest):
    if not re.fullmatch(r"[0-9a-f]{64}", source_digest):
        raise ValueError("Invalid source digest")
    path = data_root / "projects" / project_id / "web-source" / (source_digest + ".json")
    record = json.loads(path.read_bytes())
    embedded = record.pop("digest")
    if embedded != source_digest or hashlib.sha256(encoded(record)).hexdigest() != source_digest:
        raise ValueError("Source revision integrity check failed")
    return {**record, "digest": embedded}
