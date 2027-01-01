import asyncio
import json
import subprocess
import sys
import unittest
from pathlib import Path
from uuid import uuid4

import httpx
from .config import DATA, LAB_MODE, LOCAL_AUTH
from .db import Assignment, Project, engine, transaction
from .main import app
from .policy import Candidate, REQUIRED, TOOLS, rank, reputation
from .seed import seed
from .services import worker_request
from .verification import scratch


class PolicyTests(unittest.TestCase):
    def candidate(self, identity, proficiency, occupied=0):
        role = "frontend"
        return Candidate(identity, identity, identity, role, REQUIRED[role], dict.fromkeys(REQUIRED[role], proficiency),
                         "fixture", TOOLS[role], True, True, 1, occupied, 70, 0, ["structured", "expense-v1"])

    def test_ranking_and_capacity(self):
        best, alternate = self.candidate("best", 96), self.candidate("alternate", 88)
        first = rank("frontend", [alternate, best])
        self.assertEqual(first["winner_id"], "best")
        self.assertAlmostEqual(sum(first["weighted_differences"].values()), 2)
        best.occupied = 1
        second = rank("frontend", [alternate, best])
        self.assertEqual(second["winner_id"], "alternate")
        self.assertEqual(second["candidates"][1]["exclusions"], ["No capacity"])

    def test_tie_and_reputation(self):
        self.assertEqual(rank("frontend", [self.candidate("b", 80), self.candidate("a", 80)])["winner_id"], "a")
        self.assertAlmostEqual(reputation([]), 70)
        self.assertAlmostEqual(reputation([1]), 80)
        self.assertAlmostEqual(reputation([1, 0]), 60)
        self.assertEqual(reputation([], 100), 0)


class SandboxProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_codex_connection_starts_one_browser_flow(self):
        from unittest.mock import patch
        from .local_codex import LocalCodexConnection

        connection = LocalCodexConnection()
        completion = asyncio.Event()
        configured = False
        launches = 0

        async def sbx(*args, **kwargs):
            nonlocal configured, launches
            if args[:2] == ("secret", "ls"):
                return "openai" if configured else ""
            self.assertEqual(args, ("secret", "set", "openai", "--oauth"))
            launches += 1
            await completion.wait()
            configured = True
            return ""

        with patch("backend.local_codex.sbx_checked", side_effect=sbx):
            self.assertEqual(await connection.status(), "disconnected")
            self.assertEqual(await asyncio.gather(connection.connect(), connection.connect()),
                             ["connecting", "connecting"])
            self.assertEqual(await connection.status(), "connecting")
            completion.set()
            await connection.sign_in
            self.assertEqual(await connection.status(), "configured")
        self.assertEqual(launches, 1)

    async def test_node_build_requires_lockfile_and_builds_with_network_disabled(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock, patch
        from .build_profiles import NODE
        from .sandboxes import CommandResult
        from .web_build import COLLECT, PROBE, build_web_source
        from .web_source import SourceDraft

        plan = {"runtime": "node-web", "tasks": [{"id": "build", "role": "frontend"}]}
        compile(COLLECT, "collector", "exec")
        compile(PROBE, "probe", "exec")
        files = [
            {"path": "package.json", "task_id": "build", "content": '{"name":"fixture"}'},
            {"path": "pnpm-lock.yaml", "task_id": "build", "content": "lockfileVersion: '9.0'"},
        ]
        with self.assertRaisesRegex(ValueError, "missing required files"):
            SourceDraft.model_validate({"files": files[:1]}).revision(plan, 3)

        ok = CommandResult(0, "")
        worker = SimpleNamespace(execute=AsyncMock(side_effect=[
            ok, ok, CommandResult(0, json.dumps(files)),
        ]), destroy=AsyncMock())
        steps = []

        async def run(argv, *, timeout):
            steps.append(argv)
            return ok

        async def seal():
            steps.append(("network-disabled",))

        verifier = SimpleNamespace(write_text=AsyncMock(), execute=run, disable_network=seal, destroy=AsyncMock())
        with patch("backend.web_build.DockerSandboxProvider", side_effect=[
            SimpleNamespace(create=AsyncMock(return_value=worker)),
            SimpleNamespace(create=AsyncMock(return_value=verifier)),
        ]):
            revision = await build_web_source("Build a synthetic Node site", plan, 3, Mock())
        self.assertEqual(revision["runtime"], "node-web")
        self.assertEqual(steps[1][-len(NODE.install):], NODE.install)
        self.assertEqual(steps[2], ("network-disabled",))
        self.assertEqual(steps[3][-len(NODE.build):], NODE.build)
        verifier.destroy.assert_awaited_once()

    async def test_web_build_checks_submitted_files_in_a_fresh_workspace(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock, patch
        from .sandboxes import CommandResult, SandboxError
        from .web_build import build_web_source

        for runtime, entry, content in (
            ("static", "index.html", "<h1>Field notes</h1>"),
            ("python-web", "app.py", "# Synthetic inventory fixture"),
        ):
            with self.subTest(runtime=runtime):
                plan = {"runtime": runtime, "tasks": [{"id": "build", "role": "frontend"}]}
                worker = SimpleNamespace(execute=AsyncMock(side_effect=[
                    CommandResult(0, ""), CommandResult(0, json.dumps([{"path": entry, "task_id": "build", "content": content}])),
                ]), destroy=AsyncMock())
                verifier = SimpleNamespace(write_text=AsyncMock(),
                                           execute=AsyncMock(return_value=CommandResult(0, "")), destroy=AsyncMock())
                worker_provider = SimpleNamespace(create=AsyncMock(return_value=worker))
                verifier_provider = SimpleNamespace(create=AsyncMock(return_value=verifier))
                stage = Mock()
                with patch("backend.web_build.DockerSandboxProvider",
                           side_effect=[worker_provider, verifier_provider]) as provider:
                    record = await build_web_source("Synthetic brief", plan, 2, stage)
                self.assertEqual(provider.call_args_list[0].kwargs, {"codex": True})
                self.assertEqual(provider.call_args_list[1].kwargs, {})
                verifier.write_text.assert_awaited_once_with("candidate/" + entry, content)
                worker.destroy.assert_awaited_once()
                verifier.destroy.assert_awaited_once()
                self.assertEqual(record["files"][0]["content"], content)
                self.assertEqual([call.args[0] for call in stage.call_args_list], ["provisioning", "building", "checking"])

        worker.execute.reset_mock(side_effect=True)
        worker.execute.side_effect = [
            CommandResult(0, ""), CommandResult(0, json.dumps([{"path": entry, "task_id": "build", "content": content}])),
        ]
        worker.destroy.reset_mock()
        verifier.destroy.reset_mock()
        verifier.execute.return_value = CommandResult(1, "")
        with patch("backend.web_build.DockerSandboxProvider", side_effect=[worker_provider, verifier_provider]):
            with self.assertRaisesRegex(SandboxError, "startup check failed"):
                await build_web_source("Synthetic brief", plan, 2, Mock())
        worker.destroy.assert_awaited_once()
        verifier.destroy.assert_awaited_once()

    async def test_local_smoke_uses_mountless_workspace_and_cleans_up(self):
        from unittest.mock import AsyncMock, patch
        from .sandbox_smoke import smoke
        from .sandboxes import CommandResult

        async def command(*args, **kwargs):
            output = ""
            if args[0] == "settings":
                output = "false"
            if args[-1] == "probe.py" and "-c" not in args:
                output = "agenthive-sandbox-ok\n"
            return CommandResult(0, output)

        with patch("backend.sandboxes.sbx_command", new=AsyncMock(side_effect=command)) as cli:
            await smoke("docker-sbx")

        settings, create, write, execute, cleanup = [call.args for call in cli.await_args_list]
        self.assertEqual(settings, ("settings", "get", "ssh.agentForwardingEnabled"))
        self.assertEqual(create[0], "create")
        self.assertEqual(create[-1], "shell")
        self.assertIn("--skills=off", create)
        self.assertNotIn("--workspace", create)
        name = create[create.index("--name") + 1]
        self.assertIn(name, write)
        self.assertIn(name, execute)
        self.assertEqual(cleanup, ("rm", "--force", name))

    async def test_local_sandbox_is_destroyed_when_probe_fails(self):
        from unittest.mock import AsyncMock, patch
        from .sandbox_smoke import smoke
        from .sandboxes import CommandResult, SandboxError

        async def command(*args, **kwargs):
            if args[0] == "settings":
                return CommandResult(0, "false")
            return CommandResult(int(args[-1] == "probe.py" and "-c" not in args), "")

        with patch("backend.sandboxes.sbx_command", new=AsyncMock(side_effect=command)) as cli:
            with self.assertRaisesRegex(SandboxError, "expected smoke result"):
                await smoke("docker-sbx")
        self.assertEqual(cli.await_args.args[:2], ("rm", "--force"))


class WebPlannerTests(unittest.IsolatedAsyncioTestCase):
    async def test_configured_language_uses_same_planner_and_source_contract(self):
        from unittest.mock import AsyncMock, patch
        from .build_profiles import BUILD_PROFILES, BuildProfile
        from .web_plan import generate_web_plan
        from .web_source import SourceDraft

        go = BuildProfile(
            description="Go command-line agent", entry="main.go", extensions={".go"},
            kit="docker.io/example/go-tools@sha256:" + "1" * 64,
            build=("go", "build", "-o", "agent", "main.go"), start=("./agent",), health=None,
        )
        response = {"runtime": "go-maker-v1", "title": "Maker tool", "deliverable": "Run the agent", "reason": None,
                    "tasks": [{"id": "build", "title": "Build the agent", "outcome": "Runnable agent",
                               "role": "backend_lead", "skills": ["go"], "depends_on": [], "checks": ["Run fixture"]}]}
        with patch.dict(BUILD_PROFILES, {"go-maker-v1": go}), patch(
            "backend.web_plan.request_model_json", new=AsyncMock(return_value=response)
        ):
            plan = await generate_web_plan("Build a Go agent", runtime="go-maker-v1")
            source = SourceDraft(files=[dict(path="main.go", task_id="build", content="package main")])
            self.assertEqual(source.revision(plan.model_dump(), 5)["entry"], "main.go")

    async def test_selected_profile_is_retained_when_model_switches_runtime(self):
        from unittest.mock import AsyncMock, patch
        from .web_plan import generate_web_plan

        first = {"runtime": "static", "title": "Maker tool", "deliverable": "Run the agent", "reason": None,
                 "tasks": [{"id": "build", "title": "Build the agent", "outcome": "Runnable agent", "role": "backend_lead",
                            "skills": ["node"], "depends_on": [], "checks": ["Run fixture"]}]}
        with patch("backend.web_plan.request_model_json",
                   new=AsyncMock(side_effect=[first, {**first, "runtime": "node-cli"}])) as model:
            plan = await generate_web_plan("Build a small command-line agent", runtime="node-cli")
        self.assertEqual(plan.runtime, "node-cli")
        self.assertEqual(model.await_args.args[1]["properties"]["runtime"]["enum"], ["node-cli", "unsupported"])

    async def test_retries_invalid_dependency_and_sorts_valid_graph(self):
        from unittest.mock import AsyncMock, patch
        from .web_plan import generate_web_plan

        task = dict(title="Build", outcome="Working site", role="frontend", skills=["html"], checks=["Site renders"])
        first = dict(task, id="t1", depends_on=[])
        second = dict(task, id="t2", depends_on=["t1"])
        plan = dict(title="Site", deliverable="Static site", runtime="static", reason=None)
        malformed = dict(plan, tasks=[first, dict(second, depends_on=["missing"])])
        corrected = dict(plan, tasks=[second, first])
        with patch("backend.web_plan.request_model_json", new=AsyncMock(side_effect=[malformed, corrected])) as model:
            result = await generate_web_plan("Build a synthetic static website")
            self.assertEqual([task.id for task in result.tasks], ["t1", "t2"])
            self.assertEqual(model.await_count, 2)


class WebSourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_executable_acceptance_checks_evaluate_observed_behavior(self):
        import base64
        from .acceptance import BrowserCase, HttpCase, CliCase, evaluate

        base = {"task_id": "inventory", "title": "Read inventory"}
        http = HttpCase.model_validate({**base, "kind": "http", "method": "GET", "path": "/items", "status": 200,
                                      "json_match": {"path": [0, "count"], "equals": 1}}).model_dump()
        cli = CliCase.model_validate({**base, "kind": "cli", "args": ["items"], "exit_code": 0,
                                     "contains": "Watering can"}).model_dump()

        def observe(code, raw):
            return {"code": code, "body": base64.b64encode(raw).decode(), "error": None}

        passing = evaluate([http, cli], [observe(200, b'[{"count":1}]'), observe(0, b"Watering can")],
                           revision=2, digest="fixture")
        self.assertTrue(passing["passed"])
        wrong = evaluate([http], [observe(200, b'[{"count":true}]')], revision=2, digest="fixture")
        self.assertFalse(wrong["passed"])
        self.assertTrue(wrong["cases"][0]["assertions"][0]["passed"])
        self.assertFalse(wrong["cases"][0]["assertions"][1]["passed"])
        with self.assertRaises(ValueError):
            HttpCase.model_validate({**http, "path": "//other.example/items"})
        browser = BrowserCase.model_validate({**base, "kind": "browser", "path": "/",
                                             "steps": [{"action": "click", "role": "button", "label": "Save"}],
                                             "visible_text": "Saved"}).model_dump()
        self.assertTrue(evaluate([browser], [observe(0, b"")], revision=2, digest="fixture")["passed"])
        result = evaluate([browser], [{**observe(2, b""), "error": "browser_unavailable"}],
                          revision=2, digest="fixture")
        self.assertFalse(result["passed"])
        self.assertEqual(result["cases"][0]["error"], "browser_unavailable")

    async def test_swarm_assembly_requires_a_dependency_to_edit_an_existing_file(self):
        from .sandboxes import SandboxError
        from .web_swarm import assemble

        plan = {"tasks": [{"id": "first"}, {"id": "second"}]}
        original = {"path": "index.html", "task_id": "first", "content": "# First"}
        edited = {**original, "task_id": "second", "content": "# Second"}
        submissions = {"first": ({"files": [original]}, {}), "second": ({"files": [edited]}, {})}
        with self.assertRaisesRegex(SandboxError, "Conflicting changes"):
            assemble(plan, submissions, submissions.keys())
        submissions["second"] = ({"files": [edited]}, {"index.html": original})
        self.assertEqual(assemble(plan, submissions, submissions.keys()), {"index.html": edited})

    async def test_followup_assembly_preserves_unchanged_source(self):
        from .web_source import finalize_files, inherited_files
        from .web_swarm import assemble

        plan = {"runtime": "static", "tasks": [{"id": "edit"}]}
        existing = {"files": [
            {"path": "index.html", "task_id": "old", "content": "Old feature"},
            {"path": "style.css", "task_id": "old", "content": "body {}"},
        ]}
        base = inherited_files(existing)
        patch = {"files": [{"path": "index.html", "task_id": "edit", "content": "New feature"}]}
        merged = assemble(plan, {"edit": (patch, base)}, {"edit"}, base)
        record = finalize_files(merged.values(), plan, 2, inherited=True)
        self.assertEqual([f["task_id"] for f in record["files"]], ["edit", "baseline"])
        self.assertEqual(record["files"][1]["content"], "body {}")

    async def test_yarn_profile_requires_and_preserves_yarn_lock(self):
        from .web_source import SourceDraft

        plan = {"runtime": "node-yarn-web", "tasks": [{"id": "frontend"}]}
        manifest = dict(path="package.json", task_id="frontend", content='{"name":"fixture"}')
        lock = dict(path="yarn.lock", task_id="frontend", content="__metadata:\n  version: 8\n")
        with self.assertRaisesRegex(ValueError, "missing required files"):
            SourceDraft(files=[manifest]).revision(plan, 1)
        record = SourceDraft(files=[manifest, lock]).revision(plan, 1)
        self.assertEqual(record["files"][1]["content"], lock["content"])

    async def test_source_revision_rejects_unsafe_and_unattributed_files(self):
        from .web_source import SourceDraft

        plan = {"runtime": "static", "tasks": [{"id": "frontend"}]}
        root = dict(path="index.html", task_id="frontend", content="<h1>Fixture</h1>")
        first = SourceDraft(files=[root]).revision(plan, 1)
        self.assertNotEqual(first["digest"], SourceDraft(files=[root]).revision(plan, 2)["digest"])
        for row in (dict(root, path="../outside.html"), dict(root, path="INDEX.html"), dict(root, path="index.html/ui.js"),
                    dict(root, path="other.html", task_id="missing")):
            with self.subTest(row=row), self.assertRaises(ValueError):
                SourceDraft(files=[root, row]).revision(plan, 1)


@unittest.skipUnless(LOCAL_AUTH and LAB_MODE, "Requires the isolated local lab")
class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_codex_connection_is_hidden_from_other_accounts(self):
        from unittest.mock import AsyncMock, patch

        with patch("backend.main.LOCAL_WEB_BUILD", True), \
                patch("backend.main.local_codex.status", new=AsyncMock(return_value="configured")) as status:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                for token, expected in (("agenthive-local-test", 200), ("agenthive-local-isolation-test", 404)):
                    response = await client.get("/api/v1/ai/connections", headers={"Authorization": "Bearer " + token})
                    self.assertEqual(response.status_code, expected)
                response = await client.post("/api/v1/ai/connections/openai/connect",
                                             headers={"Authorization": "Bearer agenthive-local-isolation-test"})
                self.assertEqual(response.status_code, 404)
            status.assert_awaited_once()

    async def test_approved_web_source_is_saved_and_owner_scoped(self):
        from unittest.mock import AsyncMock, patch
        from .web_plan import WebPlan
        from .web_source import SourceDraft

        brief = "Build a synthetic portfolio gallery"
        project = await self.post("/projects", {"brief": brief})
        path = f"/projects/{project['id']}"
        plan = WebPlan(title="Gallery", deliverable="Browsable gallery", runtime="static", reason=None,
                       tasks=[dict(id="gallery", title="Build the gallery", outcome="Project cards",
                                   role="frontend", skills=["html"], depends_on=[], checks=["Cards render"])])
        draft = SourceDraft(files=[dict(path="index.html", task_id="gallery", content="<h1>Gallery</h1>")])
        with patch("backend.main.MODEL_PROVIDER", "ollama"), \
                patch("backend.main.generate_web_plan", new=AsyncMock(return_value=plan)), \
                patch("backend.main.generate_source", new=AsyncMock(return_value=draft)) as generate:
            planned = await self.post(path + "/web-plan", {"brief": brief, "revision": project["revision"]})
            revision = {"revision": planned["revision"]}
            await self.post(path + "/web-source", revision, expected=409)
            await self.post(path + "/web-plan/approve", revision)
            summary = await self.post(path + "/web-source", revision)
            self.assertEqual(await self.post(path + "/web-source", revision), summary)
            source = await self.get(path + "/web-source")
            self.assertEqual(source["digest"], summary["digest"])
            self.assertEqual(source["files"][0]["content"], "<h1>Gallery</h1>")
            generate.assert_awaited_once()
            outsider = {"Authorization": "Bearer agenthive-local-isolation-test"}
            self.assertEqual((await self.client.get("/api/v1" + path + "/web-source", headers=outsider)).status_code, 404)
            await self.post(path + "/web-plan", {"brief": brief + " with captions", **revision})
            self.assertEqual((await self.client.get("/api/v1" + path + "/web-source")).status_code, 404)

    async def asyncSetUp(self):
        seed()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                        headers={"Authorization": "Bearer agenthive-local-test"})

    async def test_local_build_approval_and_exact_source_export(self):
        from unittest.mock import AsyncMock, patch
        from .web_plan import WebPlan
        from .web_source import SourceDraft

        brief = "Build a synthetic field notes website"
        project = await self.post("/projects", {"brief": brief})
        path = f"/projects/{project['id']}"
        plan = WebPlan(title="Field notes", deliverable="A static site", runtime="static", reason=None,
                       tasks=[dict(id="notes", title="Build notes", outcome="Notes render", role="frontend",
                                   skills=["html"], depends_on=[], checks=["Read sample note"])])
        content = "<h1>Synthetic field notes</h1>\n"
        draft = SourceDraft(files=[dict(path="index.html", task_id="notes", content=content)])

        from .build_jobs import work_once

        async def build(brief, spec, revision, mark_stage, *, names):
            self.assertEqual(len(set(names)), 2)
            mark_stage("building")
            mark_stage("checking")
            return draft.revision(spec, revision)

        with patch("backend.main.MODEL_PROVIDER", "ollama"), patch("backend.main.LOCAL_WEB_BUILD", True), \
                patch("backend.main.generate_web_plan", new=AsyncMock(return_value=plan)), \
                patch("backend.build_jobs.build_web_source", new=AsyncMock(side_effect=build)) as runner:
            revised = await self.post(path + "/web-plan", {"brief": brief, "revision": project["revision"]})
            revision = {"revision": revised["revision"]}
            await self.post(path + "/web-build", revision, expected=409)
            runner.assert_not_awaited()
            await self.post(path + "/web-plan/approve", revision)
            initial = await self.post(path + "/web-build", revision, expected=202)
            run_path = path + "/web-build/runs/" + initial["id"]
            self.assertEqual((await self.get(run_path))["status"], "queued")
            self.assertEqual((await self.post(path + "/web-build", revision))["id"], initial["id"])
            self.assertEqual((await self.post(run_path + "/cancel", {}))["status"], "cancelled")
            run = await self.post(path + "/web-build", revision, expected=202)
            runner.assert_not_awaited()
            self.assertTrue(await work_once())
            self.assertEqual((await self.get(path + "/web-build/runs/" + run["id"]))["status"], "succeeded")
            result = (await self.get(path))["spec"]["source_draft"]
            self.assertTrue(result["startup_checked"])
            url = "/api/v1" + path + "/web-build/export"
            bundle = await self.client.get(url, params={"digest": result["digest"]})
            self.assertEqual(bundle.status_code, 200, bundle.text if bundle.status_code != 200 else "")
            with scratch(DATA) as folder:
                source = folder / "project.bundle"
                source.write_bytes(bundle.content)
                subprocess.run(["git", "-c", "core.autocrlf=false", "clone", str(source), str(folder / "clone")],
                               check=True, capture_output=True, timeout=20)
                self.assertEqual((folder / "clone" / "index.html").read_bytes(), content.encode())
            other = await self.client.get(url, params={"digest": result["digest"]},
                                          headers={"Authorization": "Bearer agenthive-local-isolation-test"})
            self.assertEqual(other.status_code, 404)
            from .db import BuildRun
            from .sandboxes import SandboxError

            interrupted = await self.post(path + "/web-build", revision, expected=202)
            with transaction(write=True) as db:
                db.get(BuildRun, interrupted["id"]).status = "running"
            interrupted_path = path + "/web-build/runs/" + interrupted["id"]
            with patch("backend.build_jobs.cleanup", new=AsyncMock(side_effect=[
                SandboxError("Docker unavailable"), None
            ])) as cleanup:
                self.assertTrue(await work_once())
                self.assertEqual((await self.get(interrupted_path))["status"], "cleaning")
                self.assertTrue(await work_once())
                self.assertEqual((await self.get(interrupted_path))["status"], "failed")
                self.assertEqual(cleanup.await_count, 2)
            self.assertEqual(runner.await_count, 1)
            self.assertEqual((await self.client.get(url, params={"digest": result["digest"]})).status_code, 200)
            started = asyncio.Event()

            async def long_build(*args, **kwargs):
                started.set()
                await asyncio.Future()

            cancellable = await self.post(path + "/web-build", revision, expected=202)
            cancel_path = path + "/web-build/runs/" + cancellable["id"]
            with patch("backend.build_jobs.build_web_source", new=AsyncMock(side_effect=long_build)), \
                    patch("backend.build_jobs.cleanup", new=AsyncMock()) as cleanup:
                worker = asyncio.create_task(work_once())
                await asyncio.wait_for(started.wait(), 3)
                self.assertTrue((await self.post(cancel_path + "/cancel", {}))["cancel_requested"])
                await asyncio.wait_for(worker, 5)
                self.assertEqual((await self.get(cancel_path))["status"], "cancelled")
                cleanup.assert_awaited_once_with(cancellable["id"])
            await self.post(path + "/web-plan", {"brief": brief + " with photos", **revision})
            self.assertEqual((await self.client.get(url, params={"digest": result["digest"]})).status_code, 409)

    async def asyncTearDown(self):
        await self.client.aclose()
        engine.dispose()

    async def test_private_preview_ticket_and_revision_restore(self):
        from unittest.mock import AsyncMock, patch
        from urllib.parse import urlsplit
        from .build_profiles import profile_digest
        from .db import PreviewRun
        from .preview_gateway import app as gateway, clock
        from .web_history import remember_revision
        from .web_source import SourceDraft, save_source

        project = await self.post("/projects", {"brief": "Build a synthetic garden page"})
        path = f"/projects/{project['id']}"
        first, second = [], []
        with transaction(write=True) as db:
            row = db.get(Project, project["id"])
            plan = {"runtime": "static", "tasks": [{"id": "page"}]}
            row.status = "planning"
            for revision, content, result in ((1, "<p>Seed</p>", first), (2, "<p>Harvest</p>", second)):
                record = SourceDraft(files=[dict(path="index.html", task_id="page", content=content)]).revision(plan, revision)
                save_source(DATA, row.id, record)
                result.append(record["digest"])
                row.revision = revision
                row.spec = {"workflow_version": "web-v1", "web_plan": plan, "approved_revision": revision,
                            "build_profile_digest": profile_digest("static"), "source_draft": {
                                **record, "startup_checked": True, "check_kind": "http"}}
                remember_revision(db, row)
        with patch("backend.main.LOCAL_WEB_BUILD", True):
            history = await self.get(path + "/web-revisions")
            self.assertEqual([row["revision"] for row in history], [2, 1])
            diff = await self.get(path + f"/web-revisions/compare?left={first[0]}&right={second[0]}")
            self.assertIn("+<p>Harvest</p>", diff[0]["diff"])
            restored = await self.post(path + "/web-revisions/restore", {"digest": first[0], "revision": 2})
            saved = restored["spec"]["source_draft"]
            self.assertEqual(restored["revision"], 3)
            self.assertEqual(saved["restored_from"], first[0])
            self.assertNotEqual(saved["digest"], first[0])
            self.assertEqual((await self.get(path + "/web-source"))["files"][0]["content"], "<p>Seed</p>")

            preview = await self.post(path + "/web-previews", {"digest": saved["digest"]}, expected=202)
            with transaction(write=True) as db:
                run = db.get(PreviewRun, preview["id"])
                run.status = "ready"
                run.expires_at = clock() + 90
            ticket_path = path + "/web-previews/" + preview["id"] + "/ticket"
            ticket = await self.post(ticket_path, {})
            bundle = await self.client.get("/api/v1" + path + "/web-previews/" + preview["id"] + "/export")
            self.assertEqual(bundle.status_code, 200)
            self.assertTrue(bundle.content.startswith(b"# v"))
            response = await self.client.post("/api/v1" + ticket_path,
                headers={"Authorization": "Bearer agenthive-local-isolation-test"})
            self.assertEqual(response.status_code, 404)
            url = urlsplit(ticket["url"])
            origin = f"{url.scheme}://{url.netloc}"
            mock_bridge = AsyncMock(return_value=(200, "text/html", None, b"<p>Seed</p>"))
            async with httpx.AsyncClient(base_url=origin, transport=httpx.ASGITransport(app=gateway)) as browser:
                self.assertEqual((await browser.get("/")).status_code, 403)
                with patch("backend.preview_gateway.bridge", new=mock_bridge):
                    self.assertEqual((await browser.post(url.path, content=url.fragment, headers={"origin": origin})).status_code, 204)
                    self.assertEqual((await browser.post(url.path, content=url.fragment, headers={"origin": origin})).status_code, 403)
                    response = await browser.get("/", headers={"Authorization": "Bearer synthetic"})
                    self.assertEqual(response.text, "<p>Seed</p>")
                    self.assertIn("form-action 'self'", response.headers["content-security-policy"])
                    self.assertNotIn("authorization", mock_bridge.await_args.args[3])
                    self.assertEqual((await browser.post("/", headers={"origin": "http://localhost:3000"})).status_code, 403)
                    await self.post(path + "/web-previews/" + preview["id"] + "/close", {})
                    self.assertEqual((await browser.get("/")).status_code, 403)
            with transaction(write=True) as db:
                db.get(PreviewRun, preview["id"]).status = "expired"
            relaunched = await self.post(path + "/web-previews", {"digest": saved["digest"]}, expected=202)
            self.assertNotEqual(relaunched["id"], preview["id"])
            self.assertEqual(relaunched["digest"], preview["digest"])

    async def test_failed_functional_checks_block_export_and_preserve_previous_verified_source(self):
        from unittest.mock import AsyncMock, patch
        from .acceptance import evaluate
        from .build_jobs import work_once
        from .web_build import FunctionalCheckError
        from .web_plan import WebPlan
        from .web_source import SourceDraft

        brief = "Build a synthetic garden inventory page"
        project = await self.post("/projects", {"brief": brief})
        path = f"/projects/{project['id']}"
        plan = WebPlan.model_validate({
            "title": "Garden", "deliverable": "Inventory page", "runtime": "static", "reason": None,
            "tasks": [{"id": "page", "title": "Inventory", "outcome": "Show watering can",
                       "role": "frontend", "skills": ["html"], "depends_on": [], "checks": ["Shows item"]}],
            "acceptance": [{"kind": "http", "task_id": "page", "title": "Shows watering can",
                            "method": "GET", "path": "/", "status": 200, "contains": "Watering can"}],
        })

        async def fake_build(_brief, plan, revision, _stage, *, names, on_verification):
            import base64

            content = "<p>Watering can</p>" if runner.await_count == 2 else "<p>Wrong item</p>"
            record = SourceDraft(files=[dict(path="index.html", task_id="page", content=content)]).revision(plan, revision)
            observation = {"code": 200, "body": base64.b64encode(content.encode()).decode(), "error": None}
            report = evaluate(plan["acceptance"], [observation], revision=revision, digest=record["digest"])
            if not report["passed"]:
                raise FunctionalCheckError(report, record)
            on_verification(report)
            return record

        with patch("backend.main.MODEL_PROVIDER", "ollama"), patch("backend.main.LOCAL_WEB_BUILD", True), \
                patch("backend.main.generate_web_plan", new=AsyncMock(return_value=plan)), \
                patch("backend.build_jobs.build_web_source", new=AsyncMock(side_effect=fake_build)) as runner:
            planned = await self.post(path + "/web-plan", {"brief": brief, "revision": project["revision"]})
            args = {"revision": planned["revision"]}
            await self.post(path + "/web-plan/approve", args)
            states = []
            for expected in ("failed", "succeeded", "failed"):
                run = await self.post(path + "/web-build", args, expected=202)
                await work_once()
                state = await self.get(path + "/web-build/runs/" + run["id"])
                self.assertEqual(state["status"], expected)
                self.assertEqual(state["verification"]["passed"], expected == "succeeded")
                states.append(state)
            self.assertEqual(states[1]["source_digest"], states[1]["verification"]["digest"])
            self.assertIsNone(states[-1]["source_digest"])
            export = "/api/v1" + path + "/web-build/export"
            self.assertEqual((await self.client.get(export, params={"digest": states[0]["verification"]["digest"]})).status_code, 409)
            self.assertEqual((await self.client.get(export, params={"digest": states[1]["source_digest"]})).status_code, 200)
            repaired = await self.post(path + "/web-plan", {
                "brief": "Repair the approved inventory check.", "revision": planned["revision"],
                "repair_run_id": states[-1]["id"],
            })
            self.assertEqual(repaired["spec"]["base_source_digest"], states[-1]["verification"]["digest"])
            self.assertEqual(repaired["spec"]["web_plan"]["acceptance"], planned["spec"]["web_plan"]["acceptance"])

    async def test_local_swarm_runs_parallel_tasks_and_persists_handoff(self):
        from unittest.mock import AsyncMock, patch
        from .build_jobs import work_once
        from .web_plan import WebPlan
        from .web_source import SourceDraft, load_source

        brief = "Build a synthetic community garden inventory"
        project = await self.post("/projects", {"brief": brief})
        path = f"/projects/{project['id']}"
        jobs = [
            ("server", "backend_lead", [], "app.py"),
            ("interface", "frontend", [], "index.html"),
            ("review", "qa", ["server", "interface"], "qa/review.md"),
        ]
        plan = WebPlan(title="Garden", deliverable="Inventory", runtime="python-web", reason=None, tasks=[
            dict(id=task_id, title=task_id, outcome="Produce " + file, role=role, skills=["forms"],
                 depends_on=dependencies, checks=["File exists"])
            for task_id, role, dependencies, file in jobs
        ])
        started = set()
        concurrent = asyncio.Event()
        names, versions = set(), set()

        async def code(_brief, spec, revision, task, agent, inputs, name):
            task_id = task["id"]
            self.assertNotIn(name, names)
            names.add(name)
            versions.add(agent["version_id"])
            started.add(task_id)
            if task_id == "review":
                self.assertEqual(set(inputs), {"app.py", "index.html"})
            else:
                if {"server", "interface"} <= started:
                    concurrent.set()
                await asyncio.wait_for(concurrent.wait(), 2)
            file = next(file for job, _, _, file in jobs if job == task_id)
            return SourceDraft(files=[dict(path=file, task_id=task_id, content="# synthetic fixture")]).revision(
                spec, revision, require_complete=False)

        with patch("backend.main.MODEL_PROVIDER", "ollama"), patch("backend.main.LOCAL_WEB_BUILD", True), \
                patch("backend.main.generate_web_plan", new=AsyncMock(return_value=plan)), \
                patch("backend.web_swarm.code_task", new=AsyncMock(side_effect=code)), \
                patch("backend.web_swarm.verify_web_source", new=AsyncMock()) as verify:
            planned = await self.post(path + "/web-plan", {"brief": brief, "revision": project["revision"]})
            args = {"revision": planned["revision"]}
            await self.post(path + "/web-plan/approve", args)
            run = await self.post(path + "/web-build", {**args, "swarm": True}, expected=202)
            self.assertTrue(await work_once())
            status_path = path + "/web-build/runs/" + run["id"]
            state = await self.get(status_path)
            self.assertEqual(state["status"], "succeeded")
            self.assertEqual(len(versions), 3)
            self.assertEqual(state["tasks"]["review"]["status"], "submitted")
            self.assertEqual((await self.get(path))["build_run"], state)
            for handoff in state["tasks"]["review"]["inputs"]:
                upstream = load_source(DATA, project["id"], handoff["digest"])
                self.assertEqual(upstream["files"][0]["task_id"], handoff["task_id"])
                shown = await self.get(status_path + f"/tasks/{handoff['task_id']}/handoff")
                self.assertEqual(shown, upstream)
            verify.assert_awaited_once()
            self.assertEqual(verify.await_args.args[0]["digest"], state["source_digest"])
            response = await self.client.get("/api/v1" + status_path,
                headers={"Authorization": "Bearer agenthive-local-isolation-test"})
            self.assertEqual(response.status_code, 404)

    async def post(self, path, body, key=None, expected=None):
        response = await self.client.post("/api/v1" + path, json=body, headers={"Idempotency-Key": key or str(uuid4())})
        if expected:
            self.assertEqual(response.status_code, expected, response.text)
        else:
            self.assertTrue(response.is_success, response.text)
        return response.json()

    async def get(self, path):
        response = await self.client.get("/api/v1" + path)
        self.assertTrue(response.is_success, response.text)
        return response.json()

    async def test_web_plan_revision_and_retry(self):
        from unittest.mock import AsyncMock, patch
        from .web_plan import WebPlan

        brief = "Build a static portfolio gallery with project details"
        project = await self.post("/projects", {"brief": brief})
        path = f"/projects/{project['id']}"
        plan = WebPlan(title="Gallery", deliverable="Browsable project gallery", runtime="static", reason=None,
                       tasks=[dict(id="gallery", title="Build the gallery", outcome="Each project appears in a grid",
                                   role="frontend", skills=["responsive-layout"], depends_on=[],
                                   checks=["Selecting a card opens its project details"])])
        with patch("backend.main.MODEL_PROVIDER", "ollama"), patch(
                "backend.main.generate_web_plan", new=AsyncMock(return_value=plan)) as generate:
            body = {"brief": brief, "revision": project["revision"]}
            key = str(uuid4())
            result = await self.post(path + "/web-plan", body, key)
            self.assertEqual(await self.post(path + "/web-plan", body, key), result)
            await self.post(path + "/web-plan", body, expected=409)
            generate.assert_awaited_once_with(brief)
            saved = await self.get(path)
            self.assertEqual(saved["spec"]["web_plan"], plan.model_dump())
            approved = await self.post(path + "/web-plan/approve", {"revision": result["revision"]})
            self.assertEqual(approved["spec"]["approved_revision"], result["revision"])
            edited = await self.post(path + "/web-plan", {"brief": brief + " and captions", "revision": result["revision"]})
            self.assertNotIn("approved_revision", edited["spec"])
            await self.post(path + "/web-plan/approve", {"revision": result["revision"]}, expected=409)
            response = await self.post(path + "/start", {"revision": edited["revision"]}, expected=409)
            self.assertEqual(response["code"], "web_execution_unavailable")
            generate.return_value = WebPlan(title="Native app", deliverable="An iOS app", runtime="unsupported",
                                            reason="Native iOS builds are unavailable", tasks=[])
            unsupported = await self.post(path + "/web-plan", {"brief": "Build a native SwiftUI app",
                                                                 "revision": edited["revision"]})
            response = await self.post(path + "/start", {"revision": unsupported["revision"]}, expected=422)
            self.assertEqual(response["code"], "unsupported_brief")

    async def test_disabled_execution_keeps_project_readable(self):
        from unittest.mock import patch

        project = await self.post("/projects", {"brief": "Track expenses in a synthetic workspace"})
        path = f"/projects/{project['id']}"
        with patch("backend.main.EXECUTION_PROVIDER", "disabled"), patch("backend.main.adapter.start") as dispatch:
            plan = await self.post(path + "/plan", {})
            self.assertFalse((await self.get(path))["execution_enabled"])
            reply = await self.post(path + "/start", {"revision": plan["revision"]}, expected=503)
            self.assertEqual(reply["code"], "execution_disabled")
            dispatch.assert_not_called()

    async def start(self):
        key = str(uuid4())
        brief = {"brief": "Track expenses and show monthly category totals"}
        project = await self.post("/projects", brief, key)
        self.assertEqual(await self.post("/projects", brief, key), project)
        self.assertEqual((await self.post("/projects", {"brief": "Other synthetic test"}, key, 409))["code"],
                         "idempotency_collision")
        path = f"/projects/{project['id']}"
        plan = await self.post(path + "/plan", {})
        await self.post(path + "/start", {"revision": plan["revision"]})
        return project, path

    async def await_terminal(self, path):
        for _ in range(100):
            project = await self.get(path)
            if project["status"] in {"delivered", "blocked", "stopped"}:
                return project
            await asyncio.sleep(.06)
        self.fail("Workflow did not reach a terminal state")

    async def test_end_to_end(self):
        project, path = await self.start()
        row = await self.await_terminal(path)
        events = await self.get(path + "/events")
        self.assertEqual(row["status"], "delivered", [event for event in events if event["kind"]=="project.blocked"])
        self.assertEqual(len({item["id"] for item in row["team"]}), 3)
        self.assertEqual(len({item["assignment_id"] for item in row["artifacts"]}), 3)
        self.assertTrue(row["workflow_recorded"])
        self.assertEqual(row["workflow"][-1]["depends_on"], ["backend_lead", "frontend", "qa"])
        contract = next(a for a in row["artifacts"] if a["file"] == "expense-contract.v1.json")
        starts = [e for e in events if e["kind"] == "task.started"]
        self.assertEqual({e["assignment_id"] for e in starts}, {a["id"] for a in row["team"]})
        self.assertEqual([e["payload"]["input_artifact_id"] for e in starts if
                          e["assignment_id"] != contract["assignment_id"]], [contract["id"]] * 2)
        self.assertTrue(all(len(item["candidates"]) > 1 for item in row["decisions"]))
        self.assertEqual([x["seq"] for x in events], list(range(1, len(events) + 1)))
        self.assertEqual(await self.get(path + "/events?after=4"), events[4:])
        cross = await self.client.get("/api/v1" + path, headers={"Authorization": "Bearer agenthive-local-isolation-test"})
        self.assertEqual(cross.status_code, 404)
        with transaction() as db:
            assignment = db.get(Assignment, row["team"][0]["id"])
            actor = row["team"][0]["agent_id"]
        payload = {"currency": "INR"}
        envelope = worker_request(assignment.id, project["id"], actor, "unavailable", "artifacts", payload)
        late = await self.client.post(f"/api/v1/assignments/{assignment.id}/artifacts",
                                      json={"payload": payload, "envelope": envelope})
        self.assertEqual(late.json()["code"], "lease_revoked")
        target = DATA / "projects" / project["id"] / "project.bundle"
        with transaction(write=True) as db:
            historical = db.get(Project, project["id"])
            historical.spec = {key: value for key, value in historical.spec.items() if key != "workflow"}
        historical = await self.get(path)
        self.assertFalse(historical["workflow_recorded"])
        self.assertEqual(historical["workflow"], row["workflow"])
        self.assertEqual(historical["artifacts"], row["artifacts"])
        export = await self.client.get("/api/v1" + path + "/export")
        self.assertEqual(export.status_code, 200)
        self.assertEqual(export.content, target.read_bytes())
        destination = target.parent / f"clone-{uuid4().hex}"
        subprocess.run(["git", "clone", str(target), str(destination)], check=True, capture_output=True)
        subprocess.run([sys.executable, str(destination / "test_cases.py")], check=True, capture_output=True)

    async def test_upstash_verifier_uploads_fixed_harness_and_deletes_box(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from .sandbox_verifier import REMOTE_FILES, verify_in_sandbox

        evidence = {
            "passed": True, "verdicts": {"backend_lead": True, "frontend": True, "qa": True},
            "hidden": [], "submitted": [], "mutation": [], "mutant_detected": True, "dashboard_bound": True,
        }
        writes, commands = [], []

        class Files:
            async def mkdir(self, path, *, parents=False):
                return None

            async def write(self, **kwargs):
                writes.append(kwargs)

        class Exec:
            async def command(self, command):
                commands.append(command)
                return SimpleNamespace(
                    exit_code=0,
                    stdout=json.dumps(evidence) if len(commands) == 3 else "",
                )

        box = SimpleNamespace(files=Files(), exec=Exec(), delete=AsyncMock())
        with scratch(DATA) as config:
            for name in ("expense-contract.v1.json", "dashboard.v1.json", "cases.v1.json"):
                (config / name).write_text("{}", encoding="utf-8")
            with patch("backend.sandbox_verifier.UPSTASH_BOX_API_KEY", "fixture-key"), patch("backend.sandboxes.AsyncEphemeralBox.create", new=AsyncMock(return_value=box)) as create:
                result = await verify_in_sandbox(config, "upstash")

        self.assertEqual(result, evidence)
        self.assertEqual(create.await_args.kwargs["runtime"], "python")
        self.assertEqual(create.await_args.kwargs["ttl"], 900)
        self.assertEqual(create.await_args.kwargs["network_policy"]["mode"], "custom")
        self.assertEqual(len(writes), len(REMOTE_FILES) + 3)
        self.assertEqual(commands[1].split()[0:3], [".agenthive-venv/bin/python", "-m", "pip"])
        self.assertIn("backend.remote_verify", commands[2])
        self.assertNotIn("UPSTASH_BOX_API_KEY", commands[2])
        box.delete.assert_awaited_once()

    async def test_upstash_execution_provider_uses_remote_verifier(self):
        from unittest.mock import AsyncMock, patch
        from .runtime import verify_revision

        evidence = {"passed": True}
        with patch("backend.runtime.EXECUTION_PROVIDER", "upstash"), patch(
            "backend.runtime.verify_in_sandbox", new=AsyncMock(return_value=evidence)
        ) as verify_remote:
            result = await verify_revision(Path("unused"))
        self.assertEqual(result, evidence)
        verify_remote.assert_awaited_once_with(Path("unused"), "upstash")

    async def test_upstash_verifier_deletes_box_on_harness_failure(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from .sandbox_verifier import verify_in_sandbox

        class Files:
            async def mkdir(self, path, *, parents=False):
                return None

            async def write(self, **kwargs):
                return None

        class Exec:
            async def command(self, command):
                return SimpleNamespace(exit_code=1, stdout="failure")

        box = SimpleNamespace(files=Files(), exec=Exec(), delete=AsyncMock())
        with scratch(DATA) as config:
            for name in ("expense-contract.v1.json", "dashboard.v1.json", "cases.v1.json"):
                (config / name).write_text("{}", encoding="utf-8")
            with patch("backend.sandbox_verifier.UPSTASH_BOX_API_KEY", "fixture-key"), patch("backend.sandboxes.AsyncEphemeralBox.create", new=AsyncMock(return_value=box)):
                with self.assertRaisesRegex(RuntimeError, "isolated Python environment"):
                    await verify_in_sandbox(config, "upstash")
        box.delete.assert_awaited_once()

    async def test_labs(self):
        for scenario in ("impersonation", "fake_reviews", "bad_work"):
            with self.subTest(scenario=scenario):
                report = await self.post("/lab/runs", {"scenario": scenario})
                self.assertEqual(report["result"], "blocked", report)
                self.assertEqual(await self.get("/lab/runs/" + report["run_id"]), report)

    async def test_stop_revokes_signed_worker_write(self):
        from unittest.mock import patch
        from .runtime import WorkerSession
        ready = asyncio.Event()
        async def hold(_session):
            ready.set()
            await asyncio.Future()
        with patch.object(WorkerSession, "accept", hold):
            project, path = await self.start()
            await asyncio.wait_for(ready.wait(), 5)
            row = await self.get(path)
            assignment_id = row["team"][0]["id"]
            await self.post(path + "/stop", {})
        final = await self.await_terminal(path)
        self.assertEqual(final["status"], "stopped")
        payload = {"accept": True}
        envelope = worker_request(assignment_id, project["id"], row["team"][0]["agent_id"], "revoked",
                                  "respond", payload)
        late = await self.client.post(f"/api/v1/assignments/{assignment_id}/respond",
                                      json={"payload": payload, "envelope": envelope})
        self.assertEqual(late.json()["code"], "lease_revoked")

    async def test_pause_and_declined_invitation(self):
        from unittest.mock import patch
        from .runtime import WorkerSession
        ready = asyncio.Event()
        release = asyncio.Event()
        decisions = 0

        async def decline_first(session):
            nonlocal decisions
            decisions += 1
            if decisions == 1:
                ready.set()
                await release.wait()
                return False
            return True

        with patch.object(WorkerSession, "accept", decline_first):
            _, path = await self.start()
            await asyncio.wait_for(ready.wait(), 5)
            await self.post(path + "/pause", {})
            release.set()
            for _ in range(30):
                if (await self.get(path))["status"] == "paused":
                    break
                await asyncio.sleep(.05)
            self.assertEqual((await self.get(path))["status"], "paused")
            await self.post(path + "/resume", {})
            project = await self.await_terminal(path)
        self.assertEqual(project["status"], "delivered")
        lead_rounds = [decision for decision in project["decisions"] if decision["role"] == "backend_lead"]
        self.assertEqual(len(lead_rounds), 2)
        self.assertNotEqual(lead_rounds[0]["winner_id"], lead_rounds[1]["winner_id"])
        self.assertEqual(project["team"][0]["status"], "declined")

    async def test_qa_replacement_preserves_verified_artifacts(self):
        from unittest.mock import patch
        from .runtime import WorkerSession
        produce = WorkerSession.contribute

        async def faulty_qa(session, contract=None, checksum=None, repair=False):
            contribution = await produce(session, contract, checksum, repair)
            if session.role == "qa" and not repair:
                step = next(step for step in contribution["cases"][0]["steps"] if step["operation"] == "totals")
                step["totals"]["Food"] += 1
            return contribution

        with patch.object(WorkerSession, "contribute", faulty_qa):
            _, path = await self.start()
            first = await self.await_terminal(path)
            self.assertEqual(first["status"], "blocked")
            await self.post(path + "/start", {"revision": first["revision"]})
            second = await self.await_terminal(path)
        self.assertEqual(second["status"], "delivered")
        self.assertTrue({row["id"] for row in first["artifacts"]}.issubset(row["id"] for row in second["artifacts"]))
        self.assertEqual(len(second["artifacts"]), 4)
        attempts = [entry for entry in second["team"] if entry["role"] == "qa"]
        self.assertEqual([attempt["status"] for attempt in attempts], ["failed", "completed"])
        self.assertNotEqual(attempts[0]["agent_id"], attempts[1]["agent_id"])


if __name__ == "__main__":
    unittest.main()
