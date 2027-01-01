"""Execution boundary shared by local and remote verification workers."""

import asyncio
import base64
import re
import shlex
import shutil
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal, Protocol
from uuid import uuid4

from upstash_box import AsyncEphemeralBox
from pydantic import TypeAdapter

from .build_profiles import RegistryHost

REGISTRY_HOSTS = TypeAdapter(tuple[RegistryHost, ...])


class SandboxError(RuntimeError):
    pass


@dataclass(frozen=True)
class SandboxSpec:
    runtime: Literal["python"]
    registries: tuple[str, ...] = ()
    ttl_seconds: int = 900

    def __post_init__(self):
        if self.runtime != "python" or not 60 <= self.ttl_seconds <= 900:
            raise ValueError("Unsupported sandbox specification")
        REGISTRY_HOSTS.validate_python(self.registries)


@dataclass(frozen=True)
class CommandResult:
    exit_code: int
    stdout: str


class Sandbox(Protocol):
    async def write_text(self, path: str, content: str) -> None: ...
    async def execute(self, argv: tuple[str, ...], *, timeout: int) -> CommandResult: ...
    async def destroy(self) -> None: ...


class SandboxProvider(Protocol):
    async def create(self, spec: SandboxSpec) -> Sandbox: ...


ROUTE_DIRECTORY = re.compile(r"(?:\[\[\.\.\.[A-Za-z0-9_-]+\]\]|\[(?:\.\.\.)?[A-Za-z0-9_-]+\]|\([A-Za-z0-9_-]+\))")


def validate_path(path: str) -> PurePosixPath:
    parts = path.split("/")
    if len(path) > 200 or any(
        not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part)
        and not (index < len(parts) - 1 and ROUTE_DIRECTORY.fullmatch(part))
        for index, part in enumerate(parts)
    ):
        raise ValueError("Invalid sandbox file path")
    return PurePosixPath(path)


@asynccontextmanager
async def open_sandbox(provider: SandboxProvider, spec: SandboxSpec):
    sandbox = await provider.create(spec)
    try:
        async with asyncio.timeout(spec.ttl_seconds):
            yield sandbox
    finally:
        await sandbox.destroy()


class UpstashSandbox:
    def __init__(self, box):
        self.box = box

    async def write_text(self, path: str, content: str) -> None:
        relative = validate_path(path)
        if relative.parent != PurePosixPath("."):
            await asyncio.wait_for(self.box.files.mkdir(str(relative.parent), parents=True), 30)
        await asyncio.wait_for(self.box.files.write(path=str(relative), content=content), 30)

    async def execute(self, argv: tuple[str, ...], *, timeout: int) -> CommandResult:
        result = await asyncio.wait_for(self.box.exec.command(shlex.join(argv)), timeout)
        return CommandResult(result.exit_code, result.stdout)

    async def destroy(self) -> None:
        await asyncio.wait_for(self.box.delete(), 30)


class UpstashProvider:
    def __init__(self, api_key: str):
        self.api_key = api_key

    async def create(self, spec: SandboxSpec) -> Sandbox:
        box = await AsyncEphemeralBox.create(
            api_key=self.api_key, runtime=spec.runtime, size="small", ttl=spec.ttl_seconds,
            network_policy={"mode": "custom", "allowed_domains": list(spec.registries)},
            timeout=120_000,
        )
        return UpstashSandbox(box)


async def sbx_command(*args: str, timeout: int = 30, data: bytes = b"", no_input: bool = True) -> CommandResult:
    executable = shutil.which("sbx")
    if executable is None:
        raise SandboxError("Install the standalone Docker Sandboxes CLI (sbx)")
    try:
        process = await asyncio.create_subprocess_exec(
            executable, *(("--no-input",) if no_input else ()), *args, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
    except FileNotFoundError as error:
        raise SandboxError("Install the standalone Docker Sandboxes CLI (sbx)") from error
    try:
        async with asyncio.timeout(timeout):
            if data:
                process.stdin.write(data)
                await process.stdin.drain()
            process.stdin.close()
            output = bytearray()
            while chunk := await process.stdout.read(65536):
                output.extend(chunk)
                if len(output) > 1024 * 1024:
                    raise SandboxError("Docker Sandbox output exceeded its limit")
            await process.wait()
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
    return CommandResult(process.returncode, output.decode("utf-8", errors="replace"))


async def sbx_checked(*args: str, timeout: int = 30, data: bytes = b"", no_input: bool = True) -> str:
    result = await sbx_command(*args, timeout=timeout, data=data, no_input=no_input)
    if result.exit_code:
        raise SandboxError(f"Docker Sandboxes command {args[0]} failed")
    return result.stdout.strip()


class DockerSandbox:
    workspace = "/home/agent/workspace"

    def __init__(self, name: str):
        self.name = name

    async def write_text(self, path: str, content: str) -> None:
        relative = validate_path(path)
        writer = (
            "import base64, sys; from pathlib import Path; p = Path(sys.argv[1]); "
            "p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(base64.b64decode(sys.stdin.buffer.read()))"
        )
        await sbx_checked(
            "exec", "--no-progress", "--workdir", self.workspace, "-i", self.name,
            "python3", "-I", "-c", writer,
            str(relative), data=base64.b64encode(content.encode("utf-8")),
        )

    async def execute(self, argv: tuple[str, ...], *, timeout: int) -> CommandResult:
        return await sbx_command(
            "exec", "--no-progress", "--workdir", self.workspace, self.name, *argv, timeout=timeout
        )

    async def destroy(self) -> None:
        await sbx_checked("rm", "--force", self.name)

    async def disable_network(self) -> None:
        await sbx_checked("policy", "deny", "network", "--sandbox", self.name, "**")


class DockerSandboxProvider:
    def __init__(self, *, codex: bool = False, kit: str | None = None, name: str | None = None,
                 browser_kit: str | None = None):
        self.codex = codex
        self.kit = kit
        self.name = name
        self.browser_kit = browser_kit

    async def create(self, spec: SandboxSpec) -> Sandbox:
        if await sbx_checked("settings", "get", "ssh.agentForwardingEnabled") != "false":
            raise SandboxError("Disable Docker Sandboxes SSH agent forwarding and restart its daemon")
        if self.codex and not await sbx_checked("secret", "ls", "--global", "--service", "openai", "--quiet"):
            raise SandboxError("Set up Codex OAuth using sbx secret set openai --oauth")
        sandbox = DockerSandbox(self.name or "agenthive-" + uuid4().hex)
        network = ("--deny-network", "**") if not self.codex and not spec.registries and not self.browser_kit else ()
        kit = tuple(argument for ref in (self.kit, self.browser_kit) if ref for argument in ("--kit", ref))
        try:
            create = asyncio.create_task(sbx_checked(
                "create", "--name", sandbox.name, "--skills=off", "--static-mcp", "none",
                "--no-progress", "--cpus", "2", "--memory", "2g", *network, *kit,
                "codex" if self.codex else "shell", timeout=240 if self.codex or self.browser_kit else 120,
            ))
            try:
                await asyncio.shield(create)
            except asyncio.CancelledError:
                await asyncio.gather(create, return_exceptions=True)
                raise
            for host in spec.registries:
                await sbx_checked("policy", "allow", "network", "--sandbox", sandbox.name, host)
        except (Exception, asyncio.CancelledError):
            try:
                names = await sbx_checked("ls", "--quiet")
                if sandbox.name in names.splitlines():
                    await sandbox.destroy()
            except (SandboxError, OSError, TimeoutError) as error:
                raise SandboxError(f"Could not confirm cleanup for {sandbox.name}") from error
            raise
        return sandbox


def sandbox_provider(name: str, *, upstash_key: str = "") -> SandboxProvider:
    if name == "docker-sbx":
        return DockerSandboxProvider()
    if name == "upstash":
        if not upstash_key:
            raise SandboxError("Configure UPSTASH_BOX_API_KEY")
        return UpstashProvider(upstash_key)
    raise SandboxError("No sandbox provider is configured")
