import asyncio
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, StrictBool, model_validator
from upstash_box import AsyncEphemeralBox

from .config import ROOT, UPSTASH_BOX_API_KEY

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


async def verify_in_upstash(config: Path) -> dict:
    box = await AsyncEphemeralBox.create(
        api_key=UPSTASH_BOX_API_KEY,
        runtime="python",
        size="small",
        ttl=900,
        network_policy={
            "mode": "custom",
            "allowed_domains": ["pypi.org", "files.pythonhosted.org"],
        },
        timeout=120_000,
    )
    try:
        await asyncio.wait_for(box.files.mkdir("agenthive/backend/starter", parents=True), timeout=30)
        await asyncio.wait_for(box.files.mkdir("agenthive/config", parents=True), timeout=30)
        for relative in REMOTE_FILES:
            content = (ROOT / relative).read_text(encoding="utf-8")
            await asyncio.wait_for(
                box.files.write(path=f"agenthive/{relative}", content=content),
                timeout=30,
            )
        for artifact in ("expense-contract.v1.json", "dashboard.v1.json", "cases.v1.json"):
            content = (config / artifact).read_text(encoding="utf-8")
            await asyncio.wait_for(
                box.files.write(path=f"agenthive/config/{artifact}", content=content),
                timeout=30,
            )

        install = "python -m pip install --disable-pip-version-check --no-input " + " ".join(PYTHON_PACKAGES)
        installed = await asyncio.wait_for(box.exec.command(install), timeout=240)
        if installed.exit_code != 0:
            raise RuntimeError("Could not install the pinned verification harness in Upstash Box")

        command = (
            "cd agenthive && LAB_MODE=true EXECUTION_PROVIDER=structured "
            "DATABASE_URL=sqlite:////tmp/agenthive.db MODEL_PROVIDER=replay "
            "AGENTHIVE_DATA=/tmp/agenthive-data python -m backend.remote_verify config"
        )
        execution = await asyncio.wait_for(box.exec.command(command), timeout=180)
        if execution.exit_code != 0:
            raise RuntimeError("The Upstash Box verification harness failed")
        try:
            evidence = RemoteEvidence.model_validate_json(execution.stdout)
        except (ValueError, TypeError) as error:
            raise RuntimeError("The Upstash Box returned invalid verification evidence") from error
        return evidence.model_dump(mode="json")
    finally:
        await asyncio.wait_for(box.delete(), timeout=30)
