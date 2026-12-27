import hashlib
import json
import re
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StringConstraints
from typing_extensions import Annotated
from uuid import uuid4

from .config import ROOT
from .starter.app import create_app

SUITE = "expense-acceptance-v1"
FILES = dict(backend_lead="expense-contract.v1.json", frontend="dashboard.v1.json", qa="cases.v1.json")
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=100, pattern=r"^[^<>\x00-\x1F]+$")]
SENSITIVE_TEXT = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bsk-[A-Za-z0-9_-]{20,}"
                            rb"|\bgh[pousr]_[A-Za-z0-9]{20,}|\bsb_secret_[A-Za-z0-9_-]{10,}")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Contract(StrictModel):
    currency: Literal["INR"]
    amount_unit: Literal["paise"]
    date_format: Literal["iso-date"]
    group_by: Literal["month", "all_time"]
    routes: tuple[Literal["POST /expenses"], Literal["GET /expenses"], Literal["DELETE /expenses/{id}"], Literal["GET /totals"]]


class Dashboard(StrictModel):
    contract_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    title: ShortText
    empty: ShortText
    loading: ShortText
    invalid: ShortText
    fields: tuple[Literal["amount_paise"], Literal["category"], Literal["date"]]
    filter: Literal["month"]
    format: Literal["INR"]
    summary: Literal["category"]


class Step(StrictModel):
    operation: Literal["add", "delete", "totals", "list"]
    date: str | None = Field(default=None, max_length=32)
    category: str | None = Field(default=None, max_length=32)
    amount: StrictInt | str | None = None
    ref: str | None = Field(default=None, pattern=r"^[a-z0-9_]{1,24}$")
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    status: Literal[200, 201, 204, 404, 422]
    totals: dict[str, StrictInt] | None = None
    count: int | None = Field(default=None, ge=0, le=50)


class Case(StrictModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    steps: list[Step] = Field(min_length=1, max_length=20)


class Cases(StrictModel):
    contract_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    cases: list[Case] = Field(min_length=1, max_length=12)


class QADesign(StrictModel):
    primary_category: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9 &-]{0,19}$")
    secondary_category: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9 &-]{0,19}$")
    first_paise: StrictInt = Field(ge=1, le=100_000)
    second_paise: StrictInt = Field(ge=1, le=100_000)
    secondary_paise: StrictInt = Field(ge=1, le=100_000)
    next_month_paise: StrictInt = Field(ge=1, le=100_000)
    expected_primary_total: StrictInt = Field(ge=1, le=200_000)
    expected_remaining_total: StrictInt = Field(ge=1, le=100_000)
    expected_next_month_total: StrictInt = Field(ge=1, le=100_000)

    def compile(self, contract_digest):
        if self.primary_category == self.secondary_category:
            raise ValueError("QA design requires two distinct categories")

        def add(amount, day, category, ref=None, status=201):
            return Step(operation="add", date=day, amount=amount, category=category, status=status, ref=ref)

        def totals(month, expected):
            return Step(operation="totals", month=month, totals=expected, status=200)

        current = "2026-08"
        following = "2026-09"
        primary, secondary = self.primary_category, self.secondary_category
        return Cases(contract_digest=contract_digest, cases=[
            Case(id="monthly_grouping_and_deletion", steps=[
                add(self.first_paise, current + "-12", primary, "first"),
                add(self.second_paise, current + "-31", primary),
                add(self.secondary_paise, current + "-31", secondary),
                add(self.next_month_paise, following + "-01", primary),
                Step(operation="list", month=current, count=3, status=200),
                totals(current, {primary: self.expected_primary_total, secondary: self.secondary_paise}),
                totals(following, {primary: self.expected_next_month_total}),
                Step(operation="delete", ref="first", status=204),
                totals(current, {primary: self.expected_remaining_total, secondary: self.secondary_paise}),
            ]),
            Case(id="invalid_values", steps=[add(amount, current + "-01", primary, status=422)
                                             for amount in (0, -1, "invalid")]),
        ])


MODELS = dict(backend_lead=Contract, frontend=Dashboard, qa=Cases)


@contextmanager
def scratch(parent):
    parent = parent.resolve()
    folder = parent / f"check-{uuid4().hex}"
    folder.mkdir(parents=True)
    try:
        yield folder
    finally:
        if folder.parent == parent and folder.name.startswith("check-"):
            shutil.rmtree(folder, ignore_errors=True)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def replay_contract():
    return Contract(currency="INR", amount_unit="paise", date_format="iso-date", group_by="month",
                    routes=("POST /expenses", "GET /expenses", "DELETE /expenses/{id}", "GET /totals"))


def replay_dashboard(base_digest):
    return Dashboard(contract_digest=base_digest, title="Monthly Expense Tracker",
                     empty="No expenses for this month.", loading="Loading expenses…",
                     invalid="Enter a positive amount, a category and a valid date.",
                     fields=("amount_paise", "category", "date"), filter="month", format="INR", summary="category")


def example_cases(base_digest):
    def expense(amount, date, ref=None, status=201, category="Food"):
        return Step(operation="add", amount=amount, date=date, ref=ref, status=status, category=category)

    return Cases(contract_digest=base_digest, cases=[
        Case(id="month_boundary", steps=[
            expense(12050, "2025-12-15", "first"), expense(7950, "2025-12-31"),
            expense(5000, "2026-01-01"), expense(3100, "2025-12-01", category="Transit"),
            Step(operation="totals", month="2025-12", status=200, totals={"Food": 20000, "Transit": 3100}),
            Step(operation="totals", month="2026-01", status=200, totals={"Food": 5000}),
            Step(operation="list", month="2025-12", status=200, count=3),
            Step(operation="delete", ref="first", status=204),
            Step(operation="totals", month="2025-12", status=200, totals={"Food": 7950, "Transit": 3100}),
        ]),
        Case(id="invalid_amounts", steps=[expense(value, "2025-12-01", status=422) for value in (0, -1, "broken")]),
    ])


def independent_cases(base_digest):
    baseline = example_cases(base_digest)
    cases = [Case(id="independent_monthly_totals", steps=baseline.cases[0].steps),
             Case(id="independent_invalid_amounts", steps=baseline.cases[1].steps)]
    cases.append(Case(id="calendar_and_category", steps=[
        Step(operation="add", amount=800, date="2025-02-29", category="Food", status=422),
        Step(operation="add", amount=800, date="2026-05-01", category="", status=422),
        Step(operation="add", amount=1300, date="2026-04-30", category="Tools", status=201),
        Step(operation="add", amount=125, date="2026-05-01", category="Tools", status=201),
        Step(operation="totals", month="2026-05", status=200, totals={"Tools": 125}),
    ]))
    return Cases(contract_digest=base_digest, cases=cases)


def run_cases(config, cases, *, mutation=False):
    results = []
    for case in cases.cases:
        references = {}
        checks = []
        with scratch(config.parent) as storage:
            client = TestClient(create_app(storage, config, mutation=mutation))
            for step in case.steps:
                expected = dict(status=step.status)
                if step.operation == "add":
                    response = client.post("/expenses", json=dict(amount_paise=step.amount, category=step.category, date=step.date))
                    if response.status_code == 201 and step.ref:
                        references[step.ref] = response.json()["id"]
                elif step.operation == "delete":
                    response = client.delete("/expenses/" + references.get(step.ref, "missing"))
                else:
                    # Reopen the application to exercise the persisted store.
                    client = TestClient(create_app(storage, config, mutation=mutation))
                    endpoint = "/totals" if step.operation == "totals" else "/expenses"
                    response = client.get(endpoint, params={"month": step.month})
                    if step.totals is not None:
                        expected["totals"] = step.totals
                    if step.count is not None:
                        expected["count"] = step.count
                observed = dict(status=response.status_code)
                if response.status_code == 200 and "totals" in expected:
                    observed["totals"] = response.json()
                if response.status_code == 200 and "count" in expected:
                    observed["count"] = len(response.json())
                checks.append(dict(operation=step.operation, input=step.model_dump(exclude_none=True),
                                   expected=expected, observed=observed, passed=observed == expected))
        results.append(dict(id=case.id, passed=all(check["passed"] for check in checks), checks=checks))
    return results


def verify(config):
    models = {role: MODELS[role].model_validate_json((config / name).read_bytes()) for role, name in FILES.items()}
    base_digest = digest(models["backend_lead"].model_dump(mode="json"))
    dashboard = models["frontend"]
    qa = models["qa"]
    hidden = run_cases(config, independent_cases(base_digest))
    submitted = run_cases(config, qa)
    mutation = run_cases(config, qa, mutation=True)
    # Attribute QA failures only when the application passes the independent suite.
    backend_passed = all(case["passed"] for case in hidden)
    mutant_detected = any(
        original["passed"] and not changed["passed"]
        and any(check["operation"] == "totals" and not check["passed"] for check in changed["checks"])
        for original, changed in zip(submitted, mutation, strict=True)
    )
    render = TestClient(create_app(config.parent / "render-check", config))
    served_dashboard = render.get("/config")
    interface_passed = (dashboard.contract_digest == base_digest and
                        served_dashboard.json() == dashboard.model_dump(mode="json") and
                        render.get("/").status_code == 200)
    verdicts = {
        "backend_lead": backend_passed,
        "frontend": interface_passed,
        "qa": (qa.contract_digest == base_digest and all(case["passed"] for case in submitted)
               and mutant_detected and len({case.id for case in qa.cases}) == len(qa.cases)) if backend_passed else None,
    }
    return dict(passed=all(verdicts.values()), verdicts=verdicts, hidden=hidden, submitted=submitted,
                mutation=mutation, mutant_detected=mutant_detected, dashboard_bound=interface_passed)


def assemble(project_dir, artifacts):
    config = project_dir / "config"
    config.mkdir(parents=True, exist_ok=True)
    for role, artifact in artifacts.items():
        content = Path(artifact).read_bytes()
        if SENSITIVE_TEXT.search(content):
            raise ValueError("Credential-shaped material is ineligible for delivery")
        (config / FILES[role]).write_bytes(content)
    return config


def bundle(project_dir, attribution, evidence):
    def git(*args):
        return subprocess.run(["git", *args], cwd=repository, check=True, capture_output=True,
                              text=True, timeout=30).stdout.strip()

    with scratch(project_dir) as repository:
        for name in ("app.py", "index.html", "test_cases.py"):
            shutil.copyfile(ROOT / "backend" / "starter" / name, repository / name)
        shutil.copytree(project_dir / "config", repository / "config")
        (repository / "requirements.txt").write_text("fastapi==0.135.1\nuvicorn==0.41.0\nhttpx==0.28.1\n", encoding="utf-8")
        (repository / ".gitignore").write_text(".local/\n__pycache__/\n.venv/\n", encoding="utf-8")
        (repository / "verification.json").write_bytes(encoded(evidence))
        (repository / "attribution.json").write_bytes(encoded(attribution))
        (repository / "README.md").write_text(
            "# Expense tracker\n\nUse a test environment. Install with `python -m pip install -r requirements.txt` and "
            "run `python app.py`. Open http://127.0.0.1:8080. Add synthetic expenses and select a month. Data persists in "
            "`.local/`. Run `python test_cases.py` to exercise the submitted cases. The reviewed starter supplies app.py "
            "and index.html. Agent contributions are in config/. See attribution.json for the corresponding assignments.\n",
            encoding="utf-8")
        target = (project_dir / "project.bundle").resolve()
        git("init", "-b", "main")
        git("add", "--all")
        git("-c", "user.name=AgentHive Test", "-c", "user.email=agenthive@example.test", "-c",
            "commit.gpgsign=false", "commit", "-m", "Verified expense tracker")
        commit = git("rev-parse", "HEAD")
        git("bundle", "create", str(target), "HEAD", "main")
        git("bundle", "verify", str(target))
        return commit
