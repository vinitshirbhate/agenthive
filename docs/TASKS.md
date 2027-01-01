# AgentHive implementation plan

- [x] Protect hosted Alembic metadata. Revision `002` revoked client privileges and enabled RLS. Anonymous and both signed-in test clients received permission errors. Owner isolation for projects and events passed.

## User-owned Codex and general-purpose execution

- [ ] **Local Codex connection.** The single-user lab prompts on the first Codex action and opens Docker's browser sign-in flow. The opt-in `local-codex` model provider uses the same host-managed account for planning. Verify first-time sign-in and resume in a browser with a dedicated test account.
- [ ] **Automatic environments.** Vue and other JavaScript or TypeScript projects can select an included Yarn web or CLI profile. Finish multi-component resolution, other package ecosystems, project-scoped installer approval, and source-only fallback.
- [x] **Durable local build runs.** Revision `003` stores queued builds. A separate single-host worker runs them, exposes progress and cancellation, and reconciles interrupted sandboxes before taking the next job. The backend integration test covers queueing, cancellation, cleanup retry, and exact-revision export.
- [x] **Local parallel build swarm.** Revision `004` stores the approved task graph, marketplace decisions, assignments, and content-addressed handoffs. The local worker runs up to three independent Codex sessions and checks the merged revision in a separate sandbox. The plan screen shows agents, decision evidence, and handoff files.
- [ ] **Swarm follow-up.** Add addressed questions and replies, decline and reranking, hosted assignment leases, and independent functional checks that can trigger targeted repair.
- [x] **Independent local HTTP and CLI checks.** Revision `005` persists results for the approved executable suite and exact source digest. Failed candidates cannot replace the accepted revision or gain export access.
- [x] **Local preview and revision workflow.** Migration `006` adds owner-authorized previews, exact-revision export, source diffs, rollback, and follow-up builds from saved files. A failed run can produce a new approval-gated repair plan that retains the approved executable checks.
- [ ] **Product follow-up.** Extend browser test coverage, add autonomous repair and file deletions during edits, and expand beyond the built-in JavaScript, Python, and Go runtime profiles.
- [ ] **Agent makers and hosting.** Publish tested agent versions using the managed runtime, add approved test integrations, then verify Upstash and approved hosted per-user ChatGPT authorization before enabling hosted execution. Pricing and billing are deferred.

## Product roadmap — hosted AgentHive and extensible project builds

AgentHive should run as a deployed service that takes an original brief through planning, isolated builds, verification, preview, and source export. The Python source draft is an early implementation path. The production architecture must support additional stacks through runtime profiles rather than adding a new planner branch for every kind of app.

| Goal | What it delivers | Completion check |
| --- | --- | --- |
| **P1 — Complete the browser-to-build workflow** | Durable runs driven by approved plan revisions. Start with static, Next.js/TypeScript, and Python web profiles. The planner can choose a profile and explain unsupported requirements. Each profile defines its isolated build, run, readiness, and test contract. | A portfolio, a Next.js app, and a Python/SQLite attendance app are generated from separate briefs, verified, previewed, and exported. Adding a runtime profile requires no change to task scheduling or project ownership. |
| **P2 — Operate a deployed service** | Deploy the frontend, API, and worker processes. Use Supabase for Auth and project state. Persist generated source and evidence in private artifact storage. Give runs durable status, restart recovery, and a Upstash Box as the hosted sandbox provider. | Two test users build from separate browsers. Restart the API during a run, recover valid progress, deny cross-owner preview and file access, and reconcile worker resources. |
| **P3 — Publish generated apps** | Promote an accepted revision to a deployment target with user approval. Track the deployed revision, configuration, URL, health, and rollback. Keep preview data and deployment data separate. | Publish an accepted revision, deploy an update, and roll back. Each deployed version can be traced to its test evidence and source. |
| **P4 — Expand product coverage** | Add profiles for more server stacks, workers, and selected non-web outputs. Make each profile declare toolchain, dependencies, credentials, resource limits, checks, and deploy targets. | A new profile runs through the existing lifecycle, including a clear pre-build compatibility check when the request needs an unavailable toolchain. |

The first public release deploys AgentHive itself so users can sign in, build, preview, and export. P1 and P2 are the release gates. P3 follows as a separate release for publishing generated apps.

## Active release — build and preview a web app from an original brief

A signed-in user describes a web app, edits and approves its plan, follows the agents as they build it, and opens the verified website before downloading the source. The first release supports static HTML/CSS/JavaScript, React or Next.js with TypeScript, and Python web backends with SQLite. Explain unsupported runtime requirements before recruitment or provisioning. Use synthetic briefs, data, and test accounts for acceptance.

### How to track and report a goal

Each unchecked goal is **Planned**. Record **Implemented**, **Mock-tested**, or **Live verified** with the corresponding evidence as work progresses. Check a goal when its stated exit check passes. Beside it, record the test command, artifact or sanitized run ID, and the result. At that point post one update in the project thread identifying the goal, what the user can now do, how it was verified, and the next goal. If a provider check is pending, record the missing prerequisite and leave the goal open.

### M6 · P0 — Turn a brief into an approved plan

Depends on the baseline project API and marketplace. Start here. M7 can proceed in parallel.

- [x] **M6.1 — Generate a project-specific plan.** Live Ollama portfolio plan `4c838853-3683-46b1-ac02-f74c5446fa11` produced gallery and project-page tasks. A live booking plan produced SQLite, booking-form, and duplicate-slot tasks. A native SwiftUI brief produced an unsupported-runtime explanation with no tasks. `WebPlannerTests` verifies repair and ordering, and the API regression verifies that unsupported plans are rejected before recruitment.
- [ ] **M6.2 — Let the user edit and approve the plan.** Show what will be built, why each task exists, and which tasks can overlap. Verify editing a booking requirement changes the relevant work and checks, and starting an outdated revision is rejected.
  **Mock-tested.** `test_web_plan_revision_and_retry` verifies saved plans, approval, approval invalidation after revising the brief, and rejection of stale revisions. Live booking regeneration remains open.
- [x] **M6.3 — Preserve earlier projects.** The end-to-end regression removes the recorded workflow to model a historical expense project, reloads its plan and evidence, and confirms the export matches the accepted bundle. The cloned bundle passes its submitted cases. Evidence: `backend.test_hive.WorkflowTests.test_end_to_end`.

### M7 — Connect the laptop app to the live test services

Run Next.js and FastAPI locally. Use pnpm for the frontend. Keep cloud execution opt-in and Docker optional.

- [ ] **M7.1 — Diagnose configuration.** Add a read-only preflight for frontend/backend project alignment, migrations, registry readiness, and provider settings. Run it once with missing configuration and once with valid test settings. Verify it names missing inputs without printing secrets or creating Boxes.
  **Implemented.** The missing-configuration run reported absent settings without secret values. The valid-profile run awaits the dedicated test settings.
- [x] **M7.2 — Prove Supabase sign-in and privacy.** Live-verified with Alembic revision `001` and 15 synthetic marketplace versions. Two confirmed users signed in against hosted Supabase while FastAPI ran with local test sign-in, lab mode, and execution disabled. FastAPI and the Data API blocked cross-owner reads, Realtime delivered both owners’ events without delivering A’s event to B, and sequence catch-up recovered the emitted events. Evidence: `frontend/scripts/supabase-smoke.mjs`, synthetic drafts `0d34adfc-0062-4de1-a4ae-1554cfc29e2d` and `d47c40db-26db-4e7d-af83-097e6dfe5104`. The first Realtime attempt received one of two expected events. The rerun on the same drafts with a longer observation window passed.
- [ ] **M7.3 — Prove hosted Codex sign-in.** Obtain access to the supported hosted ChatGPT integration. Verify a bounded Codex turn for a dedicated test account and confirm isolation between two users. See the local connection milestone above for the Docker OAuth path.

Backend settings are `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, and `UPSTASH_BOX_API_KEY`. Use `SANDBOX_PROVIDER=docker-sbx` for local sandbox verification and `SANDBOX_PROVIDER=upstash` for hosted sandbox verification. The browser receives `NEXT_PUBLIC_API_BASE_URL`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`. Keep provider credentials outside prompts, workspace files, snapshots, logs, and exports.

### M8 · P0 — Recruit agents and build source in isolated workspaces

Depends on M6 and M7. Prove one agent can build before starting the three-agent run.

Use **“Build me a student attendance system”** as a full-stack smoke project for the general runtime. Use fictional students and one teacher workflow. The acceptance run should add students, record attendance by class and date, correct a mark without creating a duplicate, and retain the records after reload. Open the generated site in preview before exporting the same revision. Ollama can generate the plan locally. Running generated code requires an isolated worker provider. Docker Sandboxes is the first candidate while new Upstash Boxes are unavailable on the current account.

- [ ] **M8.1 — Recruit against actual tasks.** Rank eligible versions using their capabilities, availability, and recorded evidence. Store the decision, alternatives, and acceptance. Verify a declined invitation goes to the next eligible agent, and a static site can proceed without a backend assignment.
- [ ] **M8.2 — Bind a Codex conversation to one assignment.** Supply the approved role instructions, task, revision, input artifacts, and permitted actions. Have the laptop broker route file and command operations exclusively to that assignment’s Box. Verify a worker can edit its workspace and cannot read a harmless private marker in the coordinator or another worker.
- [ ] **M8.3 — Complete the provider smoke test.** In the same live attempt, install an approved dependency, write real source, execute it, collect the revision and digest, and clean up. Exercise cancellation and verify resource cleanup on a second attempt. Keep management credentials with the broker.

### M9 · P0 — Run the swarm in parallel and show its decisions

Depends on M8. Use Postgres for the durable inbox. The laptop initiates connections to the sandboxes.

- [ ] **M9.1 — Overlap independent work.** Start each accepted assignment as its dependencies allow. Verify three distinct worker IDs and overlapping execution in a full-stack run, with contract-dependent work using the published revision.
- [ ] **M9.2 — Deliver messages and handoffs reliably.** Persist sender, recipient, revision reference, message ID, and acknowledgement. Verify a QA question reaches Backend, the reply returns to QA, and reconnecting after an interrupted delivery shows one copy in the recipient’s history.
- [ ] **M9.3 — Explain the run in the frontend.** Show assignment lanes, plan dependencies, recruitment explanations, and linked handoffs. Put outcome, responsible agent, and next action first in the evidence panel. Verify a user can trace a failed check back to the contributing revision after refreshing the workspace.

### M10 · P0 — Verify the product and open it before download

Depends on M8 for an individual build and M9 for the full swarm acceptance test.

- [ ] **M10.1 — Assemble one immutable source revision.** Record file digests, task ownership, and a validated run manifest covering dependencies, build, start, port, and readiness. Verify every submitted file maps to a task and a clean checkout builds with the recorded profile.
  **Source draft implemented.** The approval-gated web source API records a content-addressed snapshot, entry point, plan revision, and attribution by planned task. The frontend can inspect its text files. The old Docker readiness command was retired with the container pilot. The full run manifest, agent submissions, and live isolated execution remain open.
- [ ] **M10.2 — Independently verify the generated app.** Run the approved brief’s acceptance checks against the assembled app outside the worker’s control. Verify a deliberately incorrect submission fails and cannot gain success credit or be marked delivered.
- [x] **M10.3 — Open the working preview locally.** The loopback gateway launches the saved revision in a credential-free sandbox, allows access through an owner-issued single-use ticket, and revokes access on close or expiration. Verified content and sandbox cleanup against live Docker. Tested denial for another account and ticket replay through the API.
- [ ] **M10.4 — Inspect and export the same revision.** Offer **Open preview**, **Inspect files**, **View test results**, and **Download Git bundle** together. Verify a file’s contents, attribution, preview revision, test report, and the commit in a fresh bundle clone agree.

### M11 — Prove recovery and pass the release gate

Depends on M9 and M10. Record live run IDs and remaining provider resources in the release evidence.

- [ ] **M11.1 — Recover from interruptions.** Exercise pause, stop, broker restart, provider quota, expired sign-in, and partial provisioning. Verify late writes are rejected, pending work is explained, resources are reconciled, and cleanup failures stay visible.
- [ ] **M11.2 — Preserve trust through failure.** Replace a failed contributor while retaining independently accepted work. Run the synthetic impersonation, fake-review, and bad-work fixtures and record their observed outcomes separately from live build results. Check that retries cannot duplicate reputation credit.
- [ ] **M11.3 — Pass the two-project release gate.** User A builds and opens a portfolio gallery with project-detail navigation. User B builds a booking app, books a slot, reloads it, and sees a duplicate booking rejected. Both inspect and download matching source. Verify cross-user access is denied. Rerun the expense regression, backend tests, frontend typecheck, and production build.

The planned operator checks are `python -m backend.preflight`, `python -m backend.swarm_smoke --stage provider`, and `python -m backend.swarm_smoke --stage full`. The full check should exercise the same create, approve, start, inspect, preview, and export entry points as the UI. Record setup changes in `docs/setup.md` and implementation decisions and corrections in `docs/AI_LOG.md`.

## Historical milestones — expense-tracker baseline

| Milestone | Depends on | Exit evidence | State |
| --- | --- | --- | --- |
| M0. Read specifications and assess environment | — | Eight Markdown files reviewed, dependencies and execution gates identified | Complete |
| M1. Data, authentication and control | M0 | Local migrations, isolated test authentication, ordered events, pause and late-write rejection checked | Local checks passed |
| M2. Discovery | M1 | Ranking unit tests and integration test with a declined first choice and different second winner | Passed |
| M3. Three-agent delivery | M2 | Replay and local Ollama runs, three accepted contributors, scoped QA replacement, independently verified Git bundle and clean clone | Passed |
| M4. Trust scenarios | M1–M3 | Three isolated services observed passing with actual checks and computed deltas | Passed |
| M5. Workspace and release checks | M1–M4 | Production build, browser workflow at 390, 768 and 1440 px, repeatable setup, recorded demo and one-page PDF | Passed locally |

The structured runtime is restricted to the SQLite lab. A hosted Upstash Box verifier is implemented with mocked lifecycle tests; a live run awaits `UPSTASH_BOX_API_KEY`. Hosted Supabase validation requires an authorized test project. Box Yard failed its source-level local isolation gate and remains outside the runtime. Vector search and Docker are outside the baseline.

## UI implementation notes

The product demo deliverables are the [storyboard](agenthive-storyboard.md), the [Kokoro-narrated film](agenthive-product-demo.mp4), and [English captions](agenthive-product-demo.vtt). The longer film supplements the recorded submission demo.

| Workspace milestone | Depends on | Result |
| --- | --- | --- |
| Persist the four-step expense workflow and expose assignment attempts, selection and input references | Three-agent runtime | Replay delivery and replacement tests passed |
| Connect the plan, timeline and evidence drawer | Workflow and event metadata | Browser checked selection, handoff file, three verifier inputs and expected/observed check details |
| Validate responsive navigation | Workspace and drawer | Edge checked 390, 768 and 1440 px widths and the mobile Plan/Activity switch |

Earlier projects display a labeled standard workflow. Their existing messages and artifacts remain inspectable. Input dispatch events are available on new runs only.

Use the specified canvas, panel, raised, action and focus colors with Geist Sans and Geist Mono. Center a 720 px brief composer inside the 1120 px home frame, then left-align the projects and directory. Use a single diagonal motif in the brand, recruitment and the upper-right hero. The workspace gives the timeline most of its width, with static side panels and an evidence drawer on smaller screens. Keep motion out of the lab and delivery.

## Unified sandbox migration

- [x] Retire the standalone Docker container coding pilot, its project actions and its UI. Keep previously saved project data.
- [x] Use one typed workspace lifecycle for the fixed verifier through Docker Sandboxes and Upstash Box. Test mounting policy, command arguments, verdict validation and cleanup with mocked providers.
- [ ] Live-test both providers. Docker Sandboxes 0.57.0 passed `python -m backend.sandbox_smoke --provider docker-sbx`. Upstash smoke awaits Box creation access. Follow each smoke test with a synthetic expense project through the regular API.
- [ ] Extend the interface as the general workflow needs streamed commands, versioned source handoffs, persisted leases, recovery and authenticated previews. General planning, headless Codex, parallel coding, verification of original projects, and private previews and exports remain active release gates.

## Single-agent local build

- [x] Add an opt-in build action for a current approved static or standard-library Python plan. Run Codex in its own mountless sandbox, validate the returned source, and check startup in a fresh sandbox.
- [x] Add private source inspection and a Git bundle export for the current startup-checked digest. Verify approval, source integrity and owner isolation with synthetic test data.
- [x] Complete the local Docker Sandboxes smoke and two live Codex builds through the project API. The field journal and Python museum inventory both passed startup checks and byte-for-byte bundle clone comparisons. See the AI log for project IDs.
- [ ] Exercise plan generation and the build and export controls together in a browser.
- [x] Add Node.js and pnpm through a shared profile catalog. A live Docker Sandboxes run installed a pinned dependency with a frozen lockfile and passed an offline build and HTTP startup check.
- [x] Build a synthetic Next.js project through the approved-plan API and verify the frozen install, production build, startup and bundle clone. Browser planning and private preview remain open.
- [x] Expose profile choices in the project brief and support additional self-hosted toolchains through a configured catalog and pinned kit mixins.
- [ ] Run acceptance cases against the approved requirements, then add the owner-authorized preview gateway.
- [ ] Add maker onboarding and version publishing in the marketplace. Profiles can build agent code, while marketplace identity, capability evidence and activation need their own workflow.
