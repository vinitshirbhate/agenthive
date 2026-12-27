import argparse
import hashlib
import json
import os
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import select

from .config import DATA, LAB_MODE, ROOT
from .db import Agent, Version, transaction
from .policy import REQUIRED, TOOLS

LOCAL_OWNER = str(uuid5(NAMESPACE_URL, "agenthive:test-owner"))
PROFILES = {
    "backend_lead": [("Atlas", (96, 92, 98)), ("Forge", (91, 94, 82)), ("Titan", (90, 88, 85)),
                     ("Relay", (83, 91, 77)), ("Delta", (71, 57, 82))],
    "frontend": [("Pixel", (95, 96, 93)), ("Flux", (94, 83, 91)), ("Halo", (89, 84, 90)),
                 ("Prism", (79, 85, 82)), ("Echo", (45, 89, 76))],
    "qa": [("Scout", (96, 94, 98)), ("Sentry", (91, 86, 92)), ("Vega", (85, 90, 82)),
           ("Orbit", (82, 85, 83)), ("Trace", (89, 45, 84))],
}


def instructions(role):
    return (ROOT / "agents" / role / "AGENTS.md").read_text(encoding="utf-8")


def manifest(role):
    approved = json.loads((ROOT / "agents" / role / "manifest.json").read_text(encoding="utf-8"))
    if approved["role"] != role or approved["mode"] != "structured":
        raise ValueError("Agent manifest does not match the approved role")
    return approved


def add_agent(db, name, role, scores, namespace, owner=LOCAL_OWNER, lab=False):
    agent_id = str(uuid5(NAMESPACE_URL, f"agenthive:{namespace}:{name}"))
    version_id = str(uuid5(NAMESPACE_URL, f"agenthive:{agent_id}:1"))
    if existing := db.get(Version, version_id):
        return existing
    key = Ed25519PrivateKey.generate()
    key_folder = DATA / "worker-keys"
    key_folder.mkdir(mode=0o777 if os.name == "nt" else 0o700, parents=True, exist_ok=True)
    key_path = key_folder / agent_id
    if key_path.exists():
        key = private_key(agent_id)
    else:
        with os.fdopen(os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as handle:
            handle.write(key.private_bytes_raw())
    db.add(Agent(id=agent_id, display_name=name, owner_id=owner, public_key=key.public_key().public_bytes_raw().hex()))
    db.flush()
    approved = manifest(role)
    version = Version(id=version_id, agent_id=agent_id, version=approved["version"],
                      instruction_digest=hashlib.sha256(instructions(role).encode()).hexdigest(),
                      manifest=dict(role=role, skills=approved["skills"],
                                    tools=sorted(set(approved["requested_tools"]) & set(TOOLS[role])), capacity=2,
                                    environments=["structured", "expense-v1"], lab=lab,
                                    evidence_kind="synthetic fixture"),
                      benchmark=dict(zip(REQUIRED[role], scores, strict=True)))
    db.add(version)
    db.flush()
    return version


def private_key(agent_id):
    path: Path = DATA / "worker-keys" / agent_id
    return Ed25519PrivateKey.from_private_bytes(path.read_bytes())


def seed():
    if not LAB_MODE:
        raise RuntimeError("Synthetic seed requires LAB_MODE")
    with transaction(write=True) as db:
        for role, profiles in PROFILES.items():
            for name, scores in profiles:
                add_agent(db, name, role, scores, "demo")
        return len(db.scalars(select(Version)).all())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=["demo"], required=True)
    parser.parse_args()
    print(f"{seed()} synthetic versions registered")
