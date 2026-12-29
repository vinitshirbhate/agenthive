import asyncio
import json
import subprocess
import sys
import tempfile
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


class CodingBrokerTests(unittest.IsolatedAsyncioTestCase):
    async def test_candidate_and_verifier_run_apart(self):
        from unittest.mock import patch
        from .codex_broker import Attempt, DockerError
        attempt = Attempt(str(uuid4()), str(uuid4()), "fixture-image")
        commands = []
        exit_code = b"0"

        async def fake_docker(*args, **options):
            commands.append(args)
            if args[:2] == ("exec", "-i") and "codex" in args:
                options["on_line"](b'{"type":"item.completed","item":{"type":"file_change"}}')
            if args[0] == "exec" and "os.read" in str(args[-1]):
                return b"# synthetic endpoint fixture"
            if args[0] == "inspect":
                return exit_code
            return b""

        with patch("backend.codex_broker.docker", side_effect=fake_docker), patch.object(attempt, "progress"):
            result = await attempt.execute()
            self.assertEqual(result["code"], "# synthetic endpoint fixture")
            self.assertTrue(any(args[0] == "create" and attempt.name+"-verifier" in args for args in commands))
            self.assertTrue(any(args[0] == "run" and attempt.name+"-app" in args for args in commands))
            exit_code = b"1"
            with self.assertRaisesRegex(DockerError, "verification failed"):
                await attempt.execute()


class WebPlannerTests(unittest.IsolatedAsyncioTestCase):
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
    async def test_source_probe_uses_internal_network_and_separate_checker(self):
        from unittest.mock import AsyncMock, patch
        from .web_source_probe import probe

        commands = []

        async def capture(*args, **kwargs):
            commands.append(args)
            return b"0" if args[0] == "inspect" else b""

        with patch("backend.web_source_probe.docker", new=AsyncMock(side_effect=capture)), \
                patch("backend.web_source_probe.provision", new=AsyncMock(side_effect=capture)):
            await probe({"runtime": "python-web", "files": [{"path": "app.py", "content": "print('fixture')"}]})
        self.assertIn("--internal", commands[0])
        containers = [cmd for cmd in commands if cmd[0] == "create"]
        self.assertEqual(len(containers), 2)
        self.assertTrue(all("--cap-drop" in cmd and "--read-only" in cmd and "-p" not in cmd for cmd in containers))
        self.assertTrue(containers[0][2].endswith("-app"))
        self.assertTrue(containers[1][2].endswith("-check"))
        self.assertTrue(any(cmd[:3] == ("network", "ls", "-q") for cmd in commands))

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

    async def asyncTearDown(self):
        await self.client.aclose()
        engine.dispose()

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

    async def test_coding_pilot_stop_and_verified_source(self):
        from unittest.mock import AsyncMock, patch
        from .coding_pilot import transition
        from .codex_broker import Attempt, run_attempt

        project, path = await self.start()
        self.assertEqual((await self.await_terminal(path))["status"], "delivered")
        readiness = DATA / ("test-ready-" + uuid4().hex)
        with patch("backend.main.CODEX_PILOT", True), patch("backend.coding_pilot.HEARTBEAT", readiness):
            await self.post(path + "/coding/start", {}, expected=503)
            readiness.touch()
            job = await self.post(path + "/coding/start", {}, "pilot-first")
            self.assertEqual(await self.post(path + "/coding/start", {}, "pilot-first"), job)
            await self.post(path + "/coding/start", {}, expected=409)
            self.assertTrue(transition(project["id"], job["id"], {"queued"}, "running", "Test runner started."))
            await self.post(path + "/coding/" + job["id"] + "/stop", {})
            self.assertFalse(transition(project["id"], job["id"], {"running"}, "passed", "Late result."))
            self.assertTrue(transition(project["id"], job["id"], {"stopping"}, "stopped", "Cleanup confirmed."))
            next_job = await self.post(path + "/coding/start", {})
            attempt = Attempt(project["id"], next_job["id"], "test-image")
            self.assertTrue(transition(project["id"], next_job["id"], {"queued"}, "running", "Started."))
            with patch.object(attempt, "execute", AsyncMock(return_value={"code": "# fixture"})), \
                 patch.object(attempt, "cleanup", AsyncMock()) as cleanup:
                await run_attempt(attempt)
                cleanup.assert_awaited_once()
            record = await self.get(path)
            self.assertEqual(record["spec"]["coding_pilot"]["state"], "passed")
            self.assertEqual(record["spec"]["coding_pilot"]["code"], "# fixture")
            self.assertEqual(record["status"], "delivered")
            readiness.unlink()

    async def test_upstash_verifier_uploads_fixed_harness_and_deletes_box(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from .upstash_executor import REMOTE_FILES, verify_in_upstash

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
                    stdout=json.dumps(evidence) if len(commands) == 2 else "",
                )

        box = SimpleNamespace(files=Files(), exec=Exec(), delete=AsyncMock())
        with tempfile.TemporaryDirectory() as temporary:
            config = Path(temporary)
            for name in ("expense-contract.v1.json", "dashboard.v1.json", "cases.v1.json"):
                (config / name).write_text("{}", encoding="utf-8")
            with patch("backend.upstash_executor.AsyncEphemeralBox.create", new=AsyncMock(return_value=box)) as create:
                result = await verify_in_upstash(config)

        self.assertEqual(result, evidence)
        self.assertEqual(create.await_args.kwargs["runtime"], "python")
        self.assertEqual(create.await_args.kwargs["ttl"], 900)
        self.assertEqual(create.await_args.kwargs["network_policy"]["mode"], "custom")
        self.assertEqual(len(writes), len(REMOTE_FILES) + 3)
        self.assertEqual(commands[0].split()[0:3], ["python", "-m", "pip"])
        self.assertIn("backend.remote_verify", commands[1])
        self.assertNotIn("UPSTASH_BOX_API_KEY", commands[1])
        box.delete.assert_awaited_once()

    async def test_upstash_execution_provider_uses_remote_verifier(self):
        from unittest.mock import AsyncMock, patch
        from .runtime import verify_revision

        evidence = {"passed": True}
        with patch("backend.runtime.EXECUTION_PROVIDER", "upstash"), patch(
            "backend.runtime.verify_in_upstash", new=AsyncMock(return_value=evidence)
        ) as verify_remote:
            result = await verify_revision(Path("unused"))
        self.assertEqual(result, evidence)
        verify_remote.assert_awaited_once_with(Path("unused"))

    async def test_upstash_verifier_deletes_box_on_harness_failure(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from .upstash_executor import verify_in_upstash

        class Files:
            async def mkdir(self, path, *, parents=False):
                return None

            async def write(self, **kwargs):
                return None

        class Exec:
            async def command(self, command):
                return SimpleNamespace(exit_code=1, stdout="failure")

        box = SimpleNamespace(files=Files(), exec=Exec(), delete=AsyncMock())
        with tempfile.TemporaryDirectory() as temporary:
            config = Path(temporary)
            for name in ("expense-contract.v1.json", "dashboard.v1.json", "cases.v1.json"):
                (config / name).write_text("{}", encoding="utf-8")
            with patch("backend.upstash_executor.AsyncEphemeralBox.create", new=AsyncMock(return_value=box)):
                with self.assertRaisesRegex(RuntimeError, "install the pinned"):
                    await verify_in_upstash(config)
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
