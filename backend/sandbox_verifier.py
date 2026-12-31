from pathlib import Path

from pydantic import BaseModel, ConfigDict, StrictBool, model_validator

from .config import ROOT, UPSTASH_BOX_API_KEY
from .sandboxes import SandboxSpec, open_sandbox, sandbox_provider

REMOTE_FILES = (
    "backend/config.py",
    "backend/verification.py",
    "backend/remote_verify.py",
    "backend/starter/app.py",
    "backend/starter/index.html",
)
PYTHON_PACKAGES = (
    "fastapi==0.135.1",
    "pydantic==2.13.2",
    "httpx==0.28.1",
    "python-dotenv==1.2.1",
)


class RemoteEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passed: StrictBool
    verdicts: dict[str, StrictBool | None]
    hidden: list[dict]
    submitted: list[dict]
    mutation: list[dict]
    mutant_detected: StrictBool
    dashboard_bound: StrictBool

    @model_validator(mode="after")
    def consistent_verdicts(self):
        if set(self.verdicts) != {"backend_lead", "frontend", "qa"}:
            raise ValueError("Verification evidence is missing a role verdict")
        if self.passed != all(self.verdicts.values()):
            raise ValueError("Verification pass state does not match role verdicts")
        if self.passed and not (self.mutant_detected and self.dashboard_bound):
            raise ValueError("Verification omitted a required acceptance check")
        return self


async def verify_in_sandbox(config: Path, provider_name: str) -> dict:
    provider = sandbox_provider(provider_name, upstash_key=UPSTASH_BOX_API_KEY)
    spec = SandboxSpec("python", ("pypi.org", "files.pythonhosted.org"))
    async with open_sandbox(provider, spec) as sandbox:
        for relative in REMOTE_FILES:
            content = (ROOT / relative).read_text(encoding="utf-8")
            await sandbox.write_text(f"agenthive/{relative}", content)
        for artifact in ("expense-contract.v1.json", "dashboard.v1.json", "cases.v1.json"):
            content = (config / artifact).read_text(encoding="utf-8")
            await sandbox.write_text(f"agenthive/config/{artifact}", content)

        environment = await sandbox.execute(("python3", "-m", "venv", ".agenthive-venv"), timeout=60)
        if environment.exit_code != 0:
            raise RuntimeError("Could not create an isolated Python environment for verification")
        python = ".agenthive-venv/bin/python"
        install = (python, "-m", "pip", "--isolated", "install", "--disable-pip-version-check", "--no-input",
                   "--only-binary=:all:", *PYTHON_PACKAGES)
        installed = await sandbox.execute(install, timeout=240)
        if installed.exit_code != 0:
            raise RuntimeError("Could not install the pinned verification harness")

        command = (
            "env", "LAB_MODE=true", "EXECUTION_PROVIDER=structured", "MODEL_PROVIDER=replay",
            "DATABASE_URL=sqlite:////tmp/agenthive.db", "AGENTHIVE_DATA=/tmp/agenthive-data",
            "PYTHONPATH=agenthive", python, "-m", "backend.remote_verify", "agenthive/config",
        )
        execution = await sandbox.execute(command, timeout=180)
        if execution.exit_code != 0:
            raise RuntimeError("The sandbox verification harness failed")
        try:
            evidence = RemoteEvidence.model_validate_json(execution.stdout)
        except (ValueError, TypeError) as error:
            raise RuntimeError("The sandbox returned invalid verification evidence") from error
        return evidence.model_dump(mode="json")
