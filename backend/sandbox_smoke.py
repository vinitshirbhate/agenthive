"""Opt-in provider check using a fixed synthetic program."""

import argparse
import asyncio

from .config import UPSTASH_BOX_API_KEY
from .sandboxes import SandboxError, SandboxSpec, open_sandbox, sandbox_provider


async def smoke(name: str) -> None:
    provider = sandbox_provider(name, upstash_key=UPSTASH_BOX_API_KEY)
    async with open_sandbox(provider, SandboxSpec("python")) as sandbox:
        await sandbox.write_text("probe.py", 'print("agenthive-sandbox-ok")\n')
        result = await sandbox.execute(("python3", "-I", "probe.py"), timeout=30)
        if result.exit_code or result.stdout.strip() != "agenthive-sandbox-ok":
            raise SandboxError("Sandbox did not return the expected smoke result")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("docker-sbx", "upstash"), default="docker-sbx")
    args = parser.parse_args()
    try:
        asyncio.run(smoke(args.provider))
    except SandboxError as error:
        parser.exit(1, f"{error}\n")
    except Exception as error:
        parser.exit(1, f"Sandbox smoke failed ({type(error).__name__})\n")
    print(f"{args.provider}: workspace creation, file write, execution and cleanup passed.")


if __name__ == "__main__":
    main()
