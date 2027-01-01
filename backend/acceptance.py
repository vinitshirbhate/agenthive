"""Approved, data-only functional checks and host-side verdicts."""

import base64
import binascii
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(min_length=1, max_length=240)]
TaskId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,39}$")]
Path = Annotated[str, StringConstraints(pattern=r"^/[a-zA-Z0-9_~.,%+@/?=&\-]*$", max_length=160)]
Argument = Annotated[str, StringConstraints(pattern=r"^[^\x00-\x1f\x7f]*$", max_length=120)]
Scalar = str | int | float | bool | None
OUTPUT_LIMIT = 16384


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: TaskId
    title: Text


class JsonMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: list[Text | Annotated[int, Field(ge=0, le=1000)]] = Field(max_length=8)
    equals: Scalar


class HttpCase(Case):
    kind: Literal["http"]
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: Path
    status: int = Field(ge=200, le=499)
    body: dict[Text, Scalar] | None = Field(default=None, max_length=12)
    contains: Text | None = None
    json_match: JsonMatch | None = None

    @model_validator(mode="after")
    def validate_assertion(self):
        if self.path.startswith("//"):
            raise ValueError("Use an application-relative HTTP path")
        if self.method == "GET" and self.body is not None:
            raise ValueError("A GET check cannot send a request body")
        if self.body and any(isinstance(value, str) and len(value) > 240 for value in self.body.values()):
            raise ValueError("Acceptance input must be short synthetic text")
        if self.json_match and isinstance(self.json_match.equals, str) and len(self.json_match.equals) > 240:
            raise ValueError("Expected JSON text is too long")
        return self


class CliCase(Case):
    kind: Literal["cli"]
    args: list[Argument] = Field(max_length=8)
    exit_code: int = Field(ge=0, le=125)
    contains: Text | None = None


class FillStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["fill"]
    label: Text
    value: Text


class ClickStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["click"]
    role: Literal["button", "link", "checkbox", "tab"]
    label: Text


class BrowserCase(Case):
    kind: Literal["browser"]
    path: Path
    steps: list[Annotated[ClickStep | FillStep, Field(discriminator="action")]] = Field(max_length=4)
    visible_text: Text

    @model_validator(mode="after")
    def local_path(self):
        if self.path.startswith("//"):
            raise ValueError("Use an application-relative browser path")
        return self


AcceptanceCase = Annotated[HttpCase | CliCase | BrowserCase, Field(discriminator="kind")]


def same_json_scalar(actual, expected):
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    return isinstance(actual, (str, int, float, type(None))) and actual == expected


def _matches_json(data, check):
    try:
        value = json.loads(data)
        for key in check["path"]:
            if isinstance(key, str) and isinstance(value, dict):
                value = value[key]
            elif isinstance(key, int) and isinstance(value, list):
                value = value[key]
            else:
                return False
        return same_json_scalar(value, check["equals"])
    except (ValueError, KeyError, IndexError, RecursionError):
        return False


def evaluate(cases, observations, *, revision, digest):
    if not isinstance(observations, list) or len(observations) != len(cases) or not cases:
        raise ValueError("Verifier returned an incomplete check report")
    results = []
    for case, observed in zip(cases, observations, strict=True):
        if not isinstance(observed, dict) or set(observed) != {"code", "body", "error"}:
            raise ValueError("Verifier returned an invalid observation")
        code, raw, error = observed["code"], observed["body"], observed["error"]
        if ((code is not None and type(code) is not int) or not isinstance(raw, str)
                or len(raw) > ((OUTPUT_LIMIT + 2) // 3) * 4
                or error not in (None, "timed_out", "output_limit", "unreachable", "browser_unavailable")):
            raise ValueError("Verifier returned an invalid observation")
        try:
            body = base64.b64decode(raw, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("Verifier returned malformed output") from exc
        if len(body) > OUTPUT_LIMIT:
            raise ValueError("Verifier returned oversized output")
        expected = case["status"] if case["kind"] == "http" else case.get("exit_code", 0)
        label = {"http": "HTTP status", "cli": "Exit code", "browser": "Visible text"}[case["kind"]]
        assertions = [{"label": label,
                       "expected": expected, "observed": code, "passed": code == expected}]
        if case["kind"] == "browser":
            assertions[0] = {"label": label, "expected": case["visible_text"], "passed": code == 0}
        if case.get("contains"):
            assertions.append({"label": "Required text", "expected": case["contains"],
                               "passed": case["contains"] in body.decode("utf-8", errors="replace")})
        if check := case.get("json_match"):
            assertions.append({"label": "JSON field", "expected": check["equals"], "path": check["path"],
                               "passed": _matches_json(body, check)})
        results.append({"title": case["title"], "task_id": case["task_id"], "kind": case["kind"], "error": error,
                        "passed": not error and all(item["passed"] for item in assertions), "assertions": assertions})
    return {"revision": revision, "digest": digest, "passed": all(row["passed"] for row in results), "cases": results}
