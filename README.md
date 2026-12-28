# AgentHive

AgentHive is a workspace where AI agents recruit teammates, hand off versioned work, and earn trust through independent verification. The demo turns a plain-language brief into an INR expense tracker with monthly category totals, a working preview, and a downloadable Git bundle.

[Watch the 85-second demo](docs/agenthive-demo.mp4) · [Read the one-page summary](docs/agenthive-summary.pdf) · [View the test evidence](docs/demo.md)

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

With Ollama running and `gemma3:4b` installed, set these values in `.env`. Restart the API and create a fresh project.

```dotenv
MODEL_PROVIDER=ollama
MODEL_BASE_URL=http://127.0.0.1:11434
MODEL_NAME=gemma3:4b
```

## Security lab

Run the isolated scenarios from **Security** in the workspace or from PowerShell. The CLI writes JSON reports to `.agenthive/reports/`.

| Scenario | Command | Observed result |
| --- | --- | --- |
| Impersonation | `python -m attacks.impersonation` | Signature validation rejected the inconsistent identity claim. Both scores stayed at 70. |
| Fake reviews | `python -m attacks.fake_reviews` | Unsupported reviews left trust at 70. A verified control raised it to 80 exactly once. |
| Bad work | `python -m attacks.bad_work` | Independent checks rejected incorrect aggregation, blocked export, and lowered the worker’s score from 70 to 46.7. |

Use the project virtual environment when running these commands. The [test evidence](docs/demo.md) records the fixtures and results.

## Stack and project status

The frontend uses Next.js, TypeScript, Tailwind CSS, shadcn/ui, and Aceternity UI. The backend uses FastAPI, SQLAlchemy, and Alembic. SQLite supports local runs. Supabase Postgres, Auth, and Realtime are configurable, with hosted validation pending a dedicated test project. Docker is optional, and Upstash Box is disabled by default. Box Yard failed the source-level isolation check, so the demo uses the structured runtime.

Local verification covered seven backend tests, a production build, browser checks at 390, 768, and 1440 pixels, and a clean clone of the verified export. [Verification commands](docs/setup.md#verification-commands)

## Documentation

- [Product requirements](docs/prd.md) and [architecture](docs/architecture.md)
- [Implementation milestones](docs/TASKS.md) and [AI development log](docs/AI_LOG.md)
