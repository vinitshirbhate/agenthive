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

For a local HTTP readiness check, build the existing Docker image with `docker build -t agenthive-codex:pilot sandbox/codex` and run `python -m backend.web_source_probe <project-id> <source-digest>` from the repository root. The probe requires Docker and uses an internal network with a separate HTTP checker. It checks the static index or Python `/health` route. Feature acceptance tests, hosted execution, and a browser preview are separate milestones.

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

### Headless Codex coding pilot

The optional single-user pilot assigns the delivered project's backend lead a separate task: write a Python standard-library server that answers `GET /health`. A trusted client checks the candidate from a different container. The pilot stores the passing source and its SHA-256 digest in the workspace. It leaves the accepted project bundle and reputation untouched.

On Docker Desktop with Linux containers, start local Ollama and install a tool-capable model with the Ollama Responses API. The default model is `qwen3:8b`. The broker's relay must be able to reach Ollama at `host.docker.internal:11434`. Keep Ollama accessible only to your local environment. No OpenAI or Upstash API key is used for this pilot.

1. Complete the local setup above. In the backend `.env`, set `ENABLE_CODEX_PILOT=true` and `CODEX_OLLAMA_MODEL=qwen3:8b`. Restart the API. Keep the SQLite lab and local test authentication enabled.
2. Build the worker from the repository root: `docker build -t agenthive-codex:pilot sandbox/codex`. The fixed image contains Codex CLI, Python, and the relay/check programs. Building the image needs internet access.
3. In a separate terminal run `.\.venv\Scripts\python.exe -m backend.codex_broker`. The API queues jobs; only the broker launches containers. Use the same database and data directory for both processes.
4. Open a delivered project in **Workspace** and choose **Run coding assignment**. Follow the Builds timeline, use **Stop coding attempt** to revoke a job, and expand **Inspect verified app.py** after a pass.

The pilot is one backend assignment with standard-library dependencies. It uses disposable, non-root workers, an internal per-attempt network, a private relay restricted to local model calls, bounded scratch storage, and a separate HTTP test client. It requires Codex workspace-write sandbox support in the Linux engine. A stopped broker reconciles interrupted jobs on restart. The optional hosted Upstash path still runs only the reviewed verifier. A complete Docker-backed Codex run remains unverified until exercised on Docker Desktop.
