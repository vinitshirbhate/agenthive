"""Trusted toolchains for the local sandbox builder."""

import hashlib
import json
import os
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

ProfileId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,39}$")]
Argument = Annotated[str, StringConstraints(min_length=1, max_length=250, pattern=r"^[^\x00\r\n]+$")]
SourceName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*$", max_length=160)]
RegistryHost = Annotated[str, StringConstraints(
    max_length=253, pattern=r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)]


class BuildProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    description: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    entry: SourceName
    required_files: tuple[SourceName, ...] = Field(default=(), max_length=12)
    extensions: frozenset[Annotated[str, StringConstraints(pattern=r"^\.[a-z0-9]{1,12}$")]] = Field(min_length=1)
    toolchain: Literal["system", "node-pnpm", "node-yarn", "go-stdlib"] = "system"
    kit: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._/-]*@sha256:[a-f0-9]{64}$")] | None = None
    registries: tuple[RegistryHost, ...] = Field(default=(), max_length=8)
    install: tuple[Argument, ...] = Field(default=(), max_length=20)
    build: tuple[Argument, ...] = Field(default=(), max_length=20)
    start: tuple[Argument, ...] = Field(min_length=1, max_length=20)
    health: Annotated[str, StringConstraints(pattern=r"^/[a-zA-Z0-9/_-]*$", max_length=100)] | None = "/"

    @model_validator(mode="after")
    def validate_toolchain(self):
        if self.toolchain in {"node-pnpm", "node-yarn"} and "registry.npmjs.org" not in self.registries:
            raise ValueError("The Node toolchain requires the npm registry")
        if self.toolchain == "go-stdlib" and "dl.google.com" not in self.registries:
            raise ValueError("The Go toolchain requires the pinned download host")
        return self


STATIC = BuildProfile(
    description="Plain HTML, CSS and JavaScript with index.html at the root.",
    entry="index.html", extensions={".html", ".css", ".js", ".json", ".md"},
    start=("python3", "-m", "http.server", "8080", "--bind", "127.0.0.1"),
)
PYTHON = BuildProfile(
    description="Python standard library with app.py at the root. Listen on port 8080 and implement GET /health.",
    entry="app.py", extensions={".py", ".html", ".css", ".js", ".json", ".md"},
    start=("python3", "-B", "app.py"), health="/health",
)
NODE = BuildProfile(
    description=(
        "Node.js and pnpm web app using the requested JavaScript or TypeScript framework. "
        "Include package.json and a pnpm-lock.yaml generated with pnpm 10.15.0. "
        "Define build and start scripts. Build for production and listen on PORT (8080). "
        "The start script must serve a nonempty response at /."
    ),
    entry="package.json", required_files=("pnpm-lock.yaml",),
    extensions={".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".css", ".scss", ".html", ".json", ".yaml",
                ".yml", ".md", ".svg", ".vue", ".svelte", ".astro", ".sql"},
    toolchain="node-pnpm", registries=("registry.npmjs.org",),
    install=("pnpm", "install", "--frozen-lockfile", "--ignore-scripts", "--registry=https://registry.npmjs.org"),
    build=("pnpm", "run", "build"), start=("pnpm", "run", "start"),
)

NODE_CLI = NODE.model_copy(update={
    "description": (
        "Node.js command-line project using the requested JavaScript or TypeScript framework. "
        "Include package.json and a pnpm-lock.yaml generated with pnpm 10.15.0. "
        "Supply build and start scripts. Running start without arguments must run a bounded synthetic "
        "example and exit successfully without external services."
    ),
    "health": None,
})


def yarn_profile(profile: BuildProfile) -> BuildProfile:
    description = (
        profile.description.replace("and pnpm ", "and Yarn ")
        .replace("pnpm-lock.yaml generated with pnpm 10.15.0", "yarn.lock generated with Yarn 4.9.4")
    )
    if profile.health:
        description += " Bind to an IPv4 address. For Vite use vite preview --host 0.0.0.0 --port 8080."
    return BuildProfile.model_validate({
        **profile.model_dump(),
        "description": description,
        "required_files": ("yarn.lock",),
        "extensions": profile.extensions | {".lock"},
        "toolchain": "node-yarn",
        "install": ("yarn", "install", "--immutable", "--mode=skip-build"),
        "build": ("yarn", "run", "build"),
        "start": ("yarn", "run", "start"),
    })


PYTHON_CLI = PYTHON.model_copy(update={
    "description": "Python standard-library command-line project. Running app.py without arguments "
                   "must run a bounded synthetic example and exit successfully.",
    "health": None,
})
GO_WEB = BuildProfile(
    description="Go 1.25.5 standard-library web app with root main.go and go.mod. Serve HTTP 200 on /health at port 8080.",
    entry="main.go", required_files=("go.mod",), extensions={".go", ".mod", ".md", ".html", ".css", ".js", ".json"},
    toolchain="go-stdlib", registries=("dl.google.com",),
    build=("env", "GOTOOLCHAIN=local", "GOPROXY=off", "CGO_ENABLED=0", "go", "build", "-o", "agenthive-app", "."),
    start=("./agenthive-app",), health="/health",
)
GO_CLI = GO_WEB.model_copy(update={
    "description": "Go 1.25.5 standard-library CLI with root main.go and go.mod. With no arguments, run a synthetic example and exit.",
    "health": None,
})
BUILD_PROFILES = {
    "static": STATIC, "python-web": PYTHON, "python-cli": PYTHON_CLI,
    "node-web": NODE, "node-cli": NODE_CLI, "nextjs": NODE, "react": NODE,
    "node-yarn-web": yarn_profile(NODE), "node-yarn-cli": yarn_profile(NODE_CLI),
    "go-stdlib-web": GO_WEB, "go-stdlib-cli": GO_CLI,
}


def profile_digest(runtime: str) -> str | None:
    if profile := BUILD_PROFILES.get(runtime):
        record = profile.model_dump(mode="json")
        record["extensions"] = sorted(profile.extensions)
        return hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return None

# A deployment operator can add a pinned toolchain kit and command contract
# without a scheduler or frontend change. Project prompts never set these fields.
if profile_file := os.getenv("AGENTHIVE_BUILD_PROFILES"):
    from pydantic import TypeAdapter

    custom = TypeAdapter(dict[ProfileId, BuildProfile]).validate_python(
        json.loads(Path(profile_file).read_text(encoding="utf-8"))
    )
    if custom.keys() & (BUILD_PROFILES.keys() | {"unsupported"}):
        raise ValueError("Custom build profiles must use distinct IDs")
    BUILD_PROFILES.update(custom)
