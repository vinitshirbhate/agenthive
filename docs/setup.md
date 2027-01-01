# Run AgentHive

Use Python 3.11 or newer, Node 22.12 or newer, pnpm 10.15.0, and Git. Run these commands from the repository root in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m backend.seed --scenario demo
pnpm --dir frontend install --frozen-lockfile
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8000
```

In a second terminal, run `pnpm --dir frontend dev` and open [the local workspace](http://localhost:3000). The example environment enables localhost test sign-in and replay with synthetic registry fixtures. Start with **Try an expense tracker**, build the team, review the brief, confirm recruitment, and follow the workspace through review and delivery. Open the preview to create expenses, view monthly totals and delete transactions. Download the Git bundle and run the instructions inside the clone.

Run one API scheduler process. The project event history and artifacts persist in `.agenthive/`. Use a fresh value of `AGENTHIVE_DATA` with a new migration and seed to reset local state while preserving old evidence. Lab scenarios use a fresh isolated project per invocation. Keep the local test sign-in setup on loopback.

## Authorized live model sessions

For a new web-app draft with a live model configured, open **Project brief**, enter the desired app, and select **Generate plan**. The plan shows the target runtime, individual tasks, skills, dependencies, and acceptance checks. Edit the brief to generate another revision, or approve the current revision. A revision change clears its prior approval. Web-app planning and approval are available before the remote build and preview are connected. The SQLite replay profile retains the expense tracker workflow.

Run `python -m backend.preflight` from the repository root to check the planned hosted profile. It reports missing settings, compares the frontend and backend Supabase settings, and checks the migration level and registry in the dedicated test database. Use live provider checks to establish Box or Codex connectivity.

After approving a static or Python web plan, select **Generate source draft** and **Inspect draft files**. This uses the configured live model and stores the draft and its file digests against the approved plan revision. It labels the source as unverified and shows source as text. Editing the plan removes the prior draft from the active revision. For slower local models, increase `MODEL_TIMEOUT_SECONDS` before starting FastAPI.


Set `MODEL_PROVIDER=ollama`, `MODEL_BASE_URL=http://127.0.0.1:11434` and `MODEL_NAME` to an installed local model to use Ollama's structured output API. For a Chat Completions runner, use `MODEL_PROVIDER=openai-compatible` and its base URL, typically ending in `/v1`. The selected model must support JSON object responses. Supply `MODEL_API_KEY` only if the test runner requires it. Use an authorized no-spend test runner and synthetic briefs. For a live run, create a fresh project after restarting the API. [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

The backend lead, frontend specialist and QA specialist have separate conversation histories, assignments and signing credentials. The lead requests the two specialist roles, sees the ranked comparisons and returns invitation decisions. The server enforces the winning candidate, grants each assignment only its role tools, and stages typed JSON. A separate deterministic verifier runs independent acceptance checks and checks whether the submitted QA suite detects an incorrect total.

## Upstash Box execution

The hosted verifier is designed to run the fixed harness in a disposable Upstash Box. Mocked tests cover the adapter. Live Box execution remains unverified and requires a backend API key. To configure it, set `EXECUTION_PROVIDER=upstash` and `UPSTASH_BOX_API_KEY`. Role sessions still use the configured Ollama or OpenAI-compatible endpoint.

The backend uploads the reviewed starter, verifier, and schema-validated JSON artifacts. It creates a 15-minute Python Box with outbound access limited to PyPI package hosts, installs pinned test dependencies, then runs the hidden acceptance, submitted QA, and mutation checks against the fixed starter using FastAPI `TestClient` and SQLite. It accepts only validated JSON evidence and deletes the Box after the run. No model or database credentials are sent into the Box. The repository's structured local runner is for the isolated SQLite lab only.

The Upstash MCP is for coding-agent resource management; the application uses the Box SDK directly. To run the hosted app, add a Box API key to the backend deployment environment. Do not put it in `frontend/.env.local`, prompts, or source control.

## Dedicated Supabase test project

Set `LOCAL_TEST_AUTH=false`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` and a `DATABASE_URL` for a migration-capable database owner on the dedicated project. Use a direct or session-pooler Postgres connection. Run the Alembic migration against that database, then seed only if the installation is isolated and `LAB_MODE=true`. Create dedicated synthetic test users in Supabase Auth with email and password.

For a Supabase-only smoke test, set `EXECUTION_PROVIDER=disabled` and `LAB_MODE=false` in the serving API. You can sign in, save drafts, and read project events while execution is disabled. Run `python -m backend.preflight --profile supabase` to check connectivity, migration level, registry readiness, and matching public settings without using Upstash or Codex. Run the migration only after reviewing the hosted schema and approving its changes.

The Supabase CLI is a frontend development dependency. From the repository root, use `pnpm --dir frontend exec supabase login` for interactive sign-in and `pnpm --dir frontend exec supabase --workdir .. link --project-ref <project-ref>` to link the repository-level config.

For the hosted isolation check, create two confirmed synthetic email-and-password users in Supabase Auth. Use the ignored `frontend/.supabase-smoke.env` file for `SUPABASE_TEST_A_EMAIL`, `SUPABASE_TEST_A_PASSWORD`, `SUPABASE_TEST_B_EMAIL`, and `SUPABASE_TEST_B_PASSWORD`. With FastAPI running in the Supabase-only profile, run the following from the repo root after approving the test writes:

```powershell
node --env-file=frontend/.env.local --env-file=frontend/.supabase-smoke.env frontend/scripts/supabase-smoke.mjs
```

The check signs in, reads the marketplace, creates two synthetic drafts, and tests isolation through FastAPI, the Data API, and Realtime. It prints the draft IDs for inspection and leaves the drafts available.

Set `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` and optionally `NEXT_PUBLIC_API_BASE_URL` in `frontend/.env.local`. Enable the project's Realtime publication for the migrated events table. The API validates the user session and owner scope. The browser uses an authorized event subscription as a signal to catch up from the last sequence, with polling as a fallback.

## Verification commands

```powershell
.\.venv\Scripts\python.exe -m unittest backend.test_hive -v
.\.venv\Scripts\python.exe -m attacks.impersonation
.\.venv\Scripts\python.exe -m attacks.fake_reviews
.\.venv\Scripts\python.exe -m attacks.bad_work
pnpm --dir frontend typecheck
pnpm --dir frontend build
```

The three lab commands return a failing exit code if their assertions fail. JSON reports are written to `.agenthive/reports/`. The browser runs the same scenario services and stores their reports in the isolated lab history. **Reset view** returns the scenario rows to their initial state.

## Box Yard evaluation

Inspected source at commit `b77c685a22e44c07c0f4997fa8b1bb4f9f920961`. The API exposes task identity, task messages and stop actions. Native message routing resolves task IDs or titles and uses Box Yard project visibility rules. The task manager requests process termination and settles running tasks from the runner's terminal event or a confirmed missing process. That is insufficient to prove AgentHive assignment scope, exactly-once delivery and termination as an integrated client. [API source](https://github.com/AgentSystemLabs/box-yard/blob/b77c685a22e44c07c0f4997fa8b1bb4f9f920961/server/app.ts) [Task manager source](https://github.com/AgentSystemLabs/box-yard/blob/b77c685a22e44c07c0f4997fa8b1bb4f9f920961/server/tasks.ts#L1762)

The local worker CLI bypasses approvals and sandboxing, and the runner has a full-access Codex path. The isolated runtime gate failed at source review. Box Yard remains unintegrated and no Box Yard worker or cloud sandbox was launched. [Local Codex source](https://github.com/AgentSystemLabs/box-yard/blob/b77c685a22e44c07c0f4997fa8b1bb4f9f920961/server/codex.ts#L133) [Runner source](https://github.com/AgentSystemLabs/box-yard/blob/b77c685a22e44c07c0f4997fa8b1bb4f9f920961/runner/box-runner.mjs#L1157)

## Implementation scope

- Local verification used SQLite, replay, and an installed Ollama model. Supabase Postgres, Auth and Realtime are configurable. Hosted verification requires a dedicated Supabase test project.
- The approved application uses local persistence, a single test user and INR. Category defaults are editable examples. The brief extractor uses expense-related terms to gate supported execution.
- Discovery and invitation are internal gateway actions. Assignment response and artifact submission have signed HTTP ingress. Pause acknowledges at structured checkpoints and Stop revokes leases before cancelling the runtime task.
- Project delivery includes one accepted Git bundle. A blocked run can be retried once from the workspace. A QA-only failure keeps the verified contract and dashboard and recruits a different QA agent. Other blocked runs repeat recruitment. All contributions remain declarative.
- Workspace panels use a responsive grid and an evidence Sheet. Hosted Realtime uses sequence catch-up as its source of truth. Graph animation and vector search are deferred.
- The starter, model output and suite evidence are separate. Registry benchmark scores are labeled synthetic fixture data. See the [demo evidence](demo.md), the [recorded walkthrough](agenthive-demo.mp4), and the [one-page summary](agenthive-summary.pdf).

### Sandbox providers

AgentHive uses one execution interface for Docker Sandboxes on the laptop and Upstash Box in the cloud. Both currently run the reviewed expense verifier in an isolated workspace. The structured SQLite lab remains available without either provider.

1. For Windows, install the [standalone Docker Sandboxes CLI](https://docs.docker.com/sandboxes-cli/install/) and enable Windows Hypervisor Platform if required. Sign in with `sbx login`.
2. For a fresh installation without a network policy, run `sbx policy init deny-all`. Turn off host SSH agent forwarding with `sbx settings set ssh.agentForwardingEnabled false` and restart the sandbox daemon with `sbx daemon restart`.
3. Run `python -m backend.sandbox_smoke --provider docker-sbx` to check mountless workspace creation, file transfer, execution and cleanup.
4. Set `SANDBOX_PROVIDER=docker-sbx` and restart FastAPI to route expense verification through Docker Sandboxes. The runner allows the two PyPI package hosts within each verification sandbox. Use a dedicated Docker Sandboxes configuration with restricted outbound policy.
5. For authorized cloud testing, set `UPSTASH_BOX_API_KEY`, then run `python -m backend.sandbox_smoke --provider upstash`. This creates a temporary Box and may incur usage charges. Set `SANDBOX_PROVIDER=upstash` to enable remote verification in FastAPI after the smoke test passes.

`SANDBOX_PROVIDER` takes precedence over the existing `EXECUTION_PROVIDER` setting. Sandbox execution is opt-in. The standalone Docker container pilot, its project actions and its readiness probe have been retired. General app execution and previews are tracked in the roadmap.

### Single-agent local web builds

Use the local SQLite lab with `LOCAL_TEST_AUTH=true` and run FastAPI on loopback. Sign in to Docker with `sbx login` and disable SSH agent forwarding as described above. Run the sandbox smoke check before enabling `ENABLE_LOCAL_WEB_BUILD=true` and restarting FastAPI. Set `MODEL_PROVIDER=local-codex` if you want your own Codex connection to power planning as well. A configured Ollama provider can still handle planning.

If Docker lacks an OpenAI credential, the project prompts you to **Sign in with ChatGPT** when you first request a Codex action. Finish the authorization in the browser Docker opens on your computer, then repeat the project action. If the browser flow fails to open, run `sbx secret set openai --oauth` in your local terminal. This uses the Docker credential store for your OS account. To remove the global OpenAI credential from that store, use `sbx secret rm openai` in your terminal. That affects other local Docker Sandboxes using the same credential. Hosted per-user authorization is a separate milestone.

Upgrade the local database with `python -m alembic -c backend/alembic.ini upgrade head`. In a separate terminal with the same environment, database, and `AGENTHIVE_DATA`, start one local worker with `python -m backend.build_jobs`. The API can accept queued builds while the worker is offline.

Generate and approve a plan with an available build profile. Choose **Build with local Codex** on the plan screen. The plan shows a run ID, its progress, and a cancel control. You can refresh or close the page while the worker runs. Codex edits a mountless workspace and a separate sandbox checks the entry point. After a passing check, the plan offers **Inspect files** and **Download Git bundle** for that digest.

Queued builds survive restarts. When a worker restarts after an interrupted build, it cleans up the two sandboxes named for that run and marks the run failed so you can retry. Cleanup is retried while Docker is unavailable. A failed or cancelled build preserves any previously saved source for the same revision.

### Local marketplace swarm

Apply migration `004` with the same local Alembic command, then restart the API and build worker. Seed the synthetic marketplace if the local database has no agents. Approve a general project plan and choose **Build with agent swarm**. Each approved task recruits a marketplace version and gets its own Codex sandbox. Up to three ready tasks run in parallel.

Open the local build section to see each assignment, the recruitment scores, and the exact files and digests passed between tasks. Declare a dependency when one task needs to edit another task’s file. The worker blocks conflicting edits from independent tasks. QA tasks submit observations. A clean sandbox checks the assembled application’s startup before export.

Interrupted swarm runs use the same restart cleanup as single-agent builds. The worker reconciles all sandboxes named for the run before it accepts another build.

### Functional acceptance checks

Upgrade the local database to migration `005` and restart the API and worker. Generate a new plan to see the executable checks before you approve it. HTTP checks can make ordered requests with synthetic JSON inputs, check status codes and text, and compare a JSON field. CLI checks pass arguments to the profile’s start command and check its exit code and output.

The independent sandbox runs the approved checks on the assembled source. Open the build’s functional results in the plan to inspect the source digest and see which expectations matched. A failed check blocks that revision’s export. If an earlier build passed for the same plan, its bundle is still available and retains its own digest. Plans without executable checks report startup only. Browser behaviors without executable cases still need manual verification.

### Private previews, follow-up builds, and revision history

Apply migration `006`. Start `python -m backend.preview_gateway` from the repository root with the same local environment, database, and data directory as the API and worker. The gateway listens on loopback port 8010. Leave Docker Sandboxes running and allow localhost preview tabs in the browser.

Use **Prepare preview** after a web build passes, then select **Open preview** when it is ready. Each preview runs at its own `*.localhost` origin and expires after 15 minutes. An owner gets a single-use ticket when opening it. **Download preview source** exports that preview’s exact revision. Closing a preview clears access and releases its sandbox. Local capacity is one preview at a time. Preview requests use a bounded HTTP relay, which does not support WebSockets or forwarding the generated app’s cookies.

**Request changes** plans edits from the checked source. Workers preserve files they do not edit. File deletion and runtime changes are outside this edit path. **Plan repair** prepares a new plan from a failed build and carries forward its approved executable checks. Review and approve the repair plan before running it. **Revision history** shows file diffs and restores an old source as a new revision. Preview data lives only for that preview session.

The `go-stdlib-web` and `go-stdlib-cli` profiles install checksum-pinned Go 1.25.5 in Linux x86-64 sandboxes and build offline using the standard library. Browser checks are opt-in with `ENABLE_LOCAL_BROWSER_CHECKS=true`. They use a pinned Docker Playwright kit whose signed dependency setup needs network access. The verifier blocks outbound access before it starts the generated app. Leave the flag off if the kit cannot provision. This laptop timed out during the live kit setup.

The sandbox checks for a nonempty HTTP 200 response or a successful command exit, depending on the profile. Project-specific acceptance checks, hosted builds and interactive previews are separate milestones. This build action is restricted to local test authentication.

### Build profiles for agent makers

Describe your application or agent and name the framework in the brief. Pick a build profile on that screen or let the planner choose from the available catalog. The `node-web` and `node-cli` profiles share pinned Node.js 22.22.0 and pnpm 10.15.0 in Linux x64 sandboxes. For HTTP projects, define `build` and `start` scripts, commit a generated `pnpm-lock.yaml`, and serve port 8080. For CLI projects, let `start` demonstrate the agent with a bounded synthetic example and exit. In a clean sandbox, AgentHive installs the frozen lockfile with dependency lifecycle scripts disabled, turns off outbound networking, then builds and checks the result. The API exposes available profiles at `GET /api/v1/build-profiles`.

For a generated Vue or other Node application using Yarn, choose `node-yarn-web` or `node-yarn-cli`. These profiles provision Yarn 4.9.4 alongside Node, use `yarn.lock`, and install with `--immutable --mode=skip-build`. Use a production build and start script for web apps. AgentHive's own frontend continues to use pnpm.

To enable another language on a self-hosted AgentHive instance, point `AGENTHIVE_BUILD_PROFILES` at a JSON catalog on the API host and restart FastAPI. Each entry declares a description, required source files, permitted extensions, and commands. Supply a compatible Docker Sandboxes tool mixin pinned to an OCI digest if the language is unavailable in the base kit. For dependency installation, list exact registry hosts in the profile's `registries` field. The commands run only in the sandbox. A null `health` checks that the start command exits successfully. An HTTP path checks the response on port 8080.

The following example describes a Go command-line agent. Replace the example kit reference with the digest of your own reviewed tool mixin.

```json
{
  "go-cli-v1": {
    "description": "Go command-line agent using a synthetic fixture and standard library only.",
    "entry": "main.go",
    "extensions": [".go", ".mod", ".md", ".json"],
    "kit": "docker.io/example/go-tools@sha256:0000000000000000000000000000000000000000000000000000000000000000",
    "build": ["go", "build", "-o", "agent", "main.go"],
    "start": ["./agent"],
    "health": null
  }
}
```

Profile registration belongs to the deployment operator in this release. Ordinary project users can choose the language or framework in the brief and use any profile the operator enabled. Marketplace publishing, native target execution and project-specific feature verification are separate capabilities.
