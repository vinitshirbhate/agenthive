"""Exercise the submitted cases in a fresh database for each case."""
import json
import shutil
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

try:
    from .app import create_app
except ImportError:
    from app import create_app


def run():
    config = Path(__file__).with_name("config")
    cases = json.loads((config / "cases.v1.json").read_text(encoding="utf-8"))["cases"]
    for case in cases:
        refs = {}
        storage = config.parent / ".local" / uuid4().hex
        try:
            client = TestClient(create_app(storage, config))
            for step in case["steps"]:
                operation = step["operation"]
                if operation == "add":
                    response = client.post("/expenses", json={key: step.get(source) for key, source in
                                           [("amount_paise", "amount"), ("category", "category"), ("date", "date")]})
                    if response.status_code == 201 and step.get("ref"):
                        refs[step["ref"]] = response.json()["id"]
                elif operation == "delete":
                    response = client.delete("/expenses/" + refs.get(step.get("ref"), "missing"))
                else:
                    response = client.get("/totals" if operation == "totals" else "/expenses",
                                          params={"month": step.get("month")})
                assert response.status_code == step["status"], case["id"]
                if step.get("totals") is not None:
                    assert response.json() == step["totals"], case["id"]
                if step.get("count") is not None:
                    assert len(response.json()) == step["count"], case["id"]
        finally:
            if storage.exists():
                shutil.rmtree(storage)
        print(f"{case['id']} passed")


if __name__ == "__main__":
    run()
