"""Pinned standard-library Go toolchain installed inside a sandbox."""

BOOTSTRAP_GO = """
import hashlib, io, platform, tarfile, urllib.request
from pathlib import Path

if platform.system() != "Linux" or platform.machine() != "x86_64":
    raise SystemExit("This Go toolchain requires Linux x86_64")
limit = 65 * 1024 * 1024
with urllib.request.urlopen("https://dl.google.com/go/go1.25.5.linux-amd64.tar.gz", timeout=45) as response:
    archive = response.read(limit + 1)
if (len(archive) > limit
        or hashlib.sha256(archive).hexdigest() != "9e9b755d63b36acf30c12a9a3fc379243714c1c6d3dd72861da637f336ebb35b"):
    raise SystemExit("Go archive failed integrity validation")
root = Path(".agenthive-tools").resolve()
root.mkdir(exist_ok=True)
with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
    tar.extractall(root, filter="data")
bin_dir = root / "bin"
bin_dir.mkdir(exist_ok=True)
(bin_dir / "go").symlink_to(root / "go" / "bin" / "go")
"""
