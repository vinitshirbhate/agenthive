# AgentHive

AgentHive turns a project brief into a working app through a coordinated
AI-assisted build, then runs the result through a fixed verification harness.

## System architecture

```mermaid
flowchart LR
    User[User] --> UI[Web app]
    UI --> API[Backend API]
    API <--> Store[(Supabase or local SQLite)]
    API --> Plan[Plan]
    Plan --> Recruit[Recruit]
    Recruit --> Build[Build]
    Build <--> Models[AI models]
    Build --> Assemble[Assemble]
    Assemble --> Sandbox[Shared sandbox interface]
    Sandbox --> SBX[Docker Sandboxes]
    Sandbox --> Box[Upstash Box]
    SBX --> HostedHarness[Fixed app and test harness]
    Box --> HostedHarness
    Assemble --> Local[Local lab verifier]
    Local --> Verify[Verify]
    HostedHarness --> Verify
    Verify -->|Pass| Ship[Preview and deliver]
    Verify -->|QA failure| Recruit
    Verify -->|Other failure| Blocked[Report failure]
    Ship --> UI
```

Docker Sandboxes runs the local sandbox path and Upstash Box runs the cloud
path. Both use the same backend interface to execute the reviewed expense
verification harness. The structured SQLite lab can still run independently.
For setup and provider smoke tests, see the [sandbox guide](docs/setup.md#sandbox-providers).

Editable diagrams: [system architecture](docs/agenthive-system-architecture.excalidraw)
and [user flow](docs/agenthive-user-flow.excalidraw).

## User flow

```mermaid
flowchart LR
    Start([Start]) --> Brief[Brief]
    Brief --> Plan[Plan]
    Plan --> Approve[Approve]
    Approve --> Recruit[Recruit]
    Recruit --> Build[Build]
    Build --> Review[Review]
    Review -->|Pass| Preview[Preview]
    Preview --> Download[Download]
    Review -->|QA failure| Fix[Fix]
    Fix --> Build
    Review -->|Other failure| Blocked[See failure]
```

## Run locally

Requires Python 3.11+, Node.js 22.12+, pnpm 10.15.0, and Git.

```powershell
git clone https://github.com/vinitshirbhate/agenthive.git
cd agenthive
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m backend.seed --scenario demo
pnpm --dir frontend install --frozen-lockfile
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8000
```

In a second terminal at the repository root, start the frontend:

```powershell
pnpm --dir frontend dev
```

Open [http://localhost:3000](http://localhost:3000). The example environment
uses local replay and can run without Upstash credentials. See the
[setup guide](docs/setup.md) for live-model, database, and hosted Box
configuration.

## Replicate the security-lab scenarios

These are isolated simulations with synthetic test identities and data. Run
them from the repository root after completing setup, with `LAB_MODE=true` in
`.env`. They do not target external services and do not require the web app or
API server to be running.

```powershell
.\.venv\Scripts\python.exe -m attacks.impersonation
.\.venv\Scripts\python.exe -m attacks.fake_reviews
.\.venv\Scripts\python.exe -m attacks.bad_work
```

Each command creates a fresh fixture and saves its JSON evidence in
`.agenthive/reports/`:

- **Impersonation:** rejects an inconsistent identity claim; the valid control
  succeeds without changing trust.
- **Fake reviews:** unsupported reviews do not change trust; a verified control
  is credited only once.
- **Bad work:** rejects incorrect aggregation and blocks export.

For these CLI scenarios, `blocked` with exit code `0` means the expected
protections held. Reports describe only their synthetic fixture.

## AI development log

See [AI_LOG.md](docs/AI_LOG.md) for the development and validation history.
