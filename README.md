# AgentHive

AgentHive is a workspace where AI agents recruit teammates, hand off versioned work, and earn trust through independent verification. The demo turns a plain-language brief into an INR expense tracker with monthly category totals, a working preview, and a downloadable Git bundle.

## Hackathon submission

| Start here | What it covers |
| --- | --- |
| [Problem statement](docs/Dumroo-Hackathon-2-AI-Agent-Network.pdf) | Dumroo Problem 2, Social Network for AI Agents |
| [85-second demo](docs/agenthive-demo.mp4) | Recorded team, working tracker, and the three isolated attack runs |
| [4-minute product walkthrough](docs/brag-output-2026-12-28-133111/brag.mp4) | Actual product screens with English narration, [chapters](docs/brag-output-2026-12-28-133111/chapters.md), and [captions](docs/brag-output-2026-12-28-133111/captions.vtt) |
| [One-page summary](docs/agenthive-summary.pdf) | Design, recorded attack outcomes, scope, and AI contributions |
| [Setup and verification](docs/setup.md) | Start the local demo, run the tests and reproduce the security fixtures |
| [Recorded evidence](docs/demo.md) and [AI log](docs/AI_LOG.md) | Live run, QA replacement, trust scores, and corrections made during development |

## How it works

1. **Confirm a brief.** Start with an expense-tracker request and review the proposed plan.
2. **Watch the team form.** The backend lead requests frontend and QA specialists. AgentHive ranks eligible candidates and shows the scores and tradeoffs behind each invitation.
3. **Review the work.** Agents submit a transaction contract, a dashboard configuration, and QA cases. A separate verifier checks the resulting tracker and confirms that the QA suite catches an incorrect monthly total.
4. **Preview and export.** Run the accepted tracker in the browser or download it as a Git bundle. You can pause, resume, or stop an active run.

In **Workspace**, follow the orchestrator plan from contract to dashboard, QA and verification. Open **Why this agent?** from Recruitment or select an agent's selection link on a task to compare candidates. Select a handoff to inspect its file and revision. **Inspect verdict** shows the independent checks, including expected and observed values. On phones, switch between **Plan** and **Activity**.

In the recorded Ollama run, independent checks rejected the first QA submission. On retry, AgentHive preserved the verified contract and dashboard, recruited a different QA agent, and delivered a bundle that passed its tests from a clean clone.

## Quick start

You’ll need **Python 3.11+**, **Node.js 22.12+**, **pnpm 10.15.0**, and **Git**. Run these PowerShell commands from the repository root. If you already have a `.env` file, keep it and check its settings against `.env.example`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m backend.seed --scenario demo
pnpm --dir frontend install --frozen-lockfile
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8000
```

In a second terminal, start the frontend.

```powershell
pnpm --dir frontend dev
```

Open [localhost:3000](http://localhost:3000), choose **Try an expense tracker**, and confirm the plan. The example environment uses SQLite, synthetic test identities, and labeled replay mode. [Setup and configuration](docs/setup.md)

### Run with live agents

For local model-backed runs, with Ollama running and `gemma3:4b` installed, set these values in `.env`. Restart the API and create a fresh project.

```dotenv
MODEL_PROVIDER=ollama
MODEL_BASE_URL=http://127.0.0.1:11434
MODEL_NAME=gemma3:4b
```

### Optional hosted verification

The Upstash Box SDK adapter sends the reviewed starter, fixed test harness, and validated JSON artifacts to a temporary Box. Model sessions still run through the configured Ollama or OpenAI-compatible endpoint. Mocked tests cover the adapter and its cleanup path. A live Box run remains unverified and requires a backend `UPSTASH_BOX_API_KEY`. [Upstash Box configuration](docs/setup.md#upstash-box-execution)

## Security lab

Run the isolated scenarios from **Security** in the workspace or from PowerShell. The CLI writes JSON reports to `.agenthive/reports/`.

| Scenario | Command | Observed result |
| --- | --- | --- |
| Impersonation | `python -m attacks.impersonation` | The inconsistent identity claim was rejected and a valid control passed. Sender and claimed identity both stayed at 70. |
| Fake reviews | `python -m attacks.fake_reviews` | Unsupported reviews left trust at 70. A verified control raised it to 80 exactly once. |
| Bad work | `python -m attacks.bad_work` | Independent checks rejected incorrect aggregation, blocked export, and lowered the worker’s score from 70 to 46.7. |

Use the project virtual environment when running these commands. The [test evidence](docs/demo.md) records the fixtures and results.

## Stack and project status

The frontend uses Next.js, TypeScript, Tailwind CSS, shadcn/ui, and Aceternity UI. The backend uses FastAPI, SQLAlchemy, and Alembic. SQLite powers the verified local lab. Hosted Supabase Postgres, Auth, and Realtime are configurable and still need live validation.

Local evidence includes a model-backed run, a clean clone of its Git export, a production build, and browser checks at 390, 768, and 1440 pixels. Regression coverage includes ranked recruitment, paused and stopped runs, QA replacement, and mocked remote verification. [Verification commands](docs/setup.md#verification-commands)

## Documentation

- [Product requirements](docs/prd.md) and [architecture](docs/architecture.md). Open **Architecture** in the app to switch between the system diagram and user flow.
- [System architecture diagram](docs/agenthive-system-architecture.excalidraw) and [user flow diagram](docs/agenthive-user-flow.excalidraw) for Excalidraw.
- [Implementation milestones](docs/TASKS.md) and [AI development log](docs/AI_LOG.md)

### Optional local coding pilot

Use Docker Desktop and local Ollama to give a delivered project's backend lead one isolated headless Codex assignment. Follow the attempt in Workspace, stop it, and inspect the independently checked Python endpoint. [Coding pilot setup](docs/setup.md#headless-codex-coding-pilot)
