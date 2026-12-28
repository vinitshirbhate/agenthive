import json
import sys
from pathlib import Path

from .verification import verify


if len(sys.argv) != 2:
    raise SystemExit("Pass the assembled configuration directory")

print(json.dumps(verify(Path(sys.argv[1])), separators=(",", ":")))
