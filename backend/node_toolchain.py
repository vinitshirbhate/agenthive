"""Pinned Node and pnpm bootstrap code executed inside the sandbox."""

BOOTSTRAP = """
import base64, hashlib, io, os, platform, tarfile, urllib.request
from pathlib import Path

if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
    raise ValueError("This Node toolchain requires Linux x64")

root = Path(".agenthive-tools").resolve()
root.mkdir(exist_ok=True)
packages = (
    ("node", "node-linux-x64/-/node-linux-x64-22.22.0.tgz",
     "IUPhYvEZMuxK5isuiosZwtFGZb7Q/M12pG3JrWF12azSAxSnAoRira5Nlt6FuWvxQJglRQVltLoBwPNPOUYXKw=="),
    ("pnpm", "pnpm/-/pnpm-10.15.0.tgz",
     "SG68JZ0+mZpOhpHOA7XKxKccvso5Nyqbdiy1AM/fCHPiyxar49lRse4s8BJQPwJ7mLZYTk3yJSTgx0UNnseqew=="),
)
limit = 64 * 1024 * 1024
for destination, path, integrity in packages:
    with urllib.request.urlopen("https://registry.npmjs.org/" + path, timeout=40) as response:
        archive = response.read(limit + 1)
    if len(archive) > limit or hashlib.sha512(archive).digest() != base64.b64decode(integrity):
        raise ValueError("Sandbox toolchain archive did not match the pinned package")
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(root / destination, filter="data")

bin_path = root / "bin"
bin_path.mkdir(exist_ok=True)
(bin_path / "node").symlink_to(root / "node/package/bin/node")
(bin_path / "pnpm").symlink_to(root / "pnpm/package/bin/pnpm.cjs")
"""
