# AI development log

Added a loopback-only preview gateway with owner-issued one-use tickets, exact-source export, expiry, and sandbox cleanup. Added source history, diffs, restore as a new revision, and approval-gated edits and repairs from saved source. Repairs retain the previous approved checks. The live Docker preview served an isolated synthetic page to the authorized session and removed its sandbox after close. The built-in Go CLI fixture also compiled offline and passed its output check.

Implemented a bounded browser test format. The first Playwright kit attempt denied network before its signed dependencies could install. Moved that restriction after kit setup and retried. The retry timed out during provisioning on this host. Browser checks remain opt-in, and a missing browser runtime is reported separately from an application check failure. Hosted Upstash and ChatGPT authorization were left untouched. Applied revision `006` locally.

Added approval-visible HTTP and CLI acceptance cases for general builds and persisted results by source digest in revision `005`. The fixed verifier collects bounded observations in a fresh sandbox and the host evaluates the approved expectations. Failed checks preserve the previous accepted source and block export of the failed candidate. In a live Docker test both inventory apps started and accepted a create request. The corrected version returned the new item and passed both checks. The version that discarded the write failed the repeat read despite returning HTTP 200. CLI verdict handling and the export gate have regression coverage. All 29 backend tests and the frontend production build passed. Applied `005` to the existing local workspace.

Added the local marketplace swarm alongside the single-agent build. Ranking uses task skill overlap, registry role benchmarks, and existing reputation. Current seeded benchmark evidence is synthetic. The worker persists decisions and hands off exact source digests. Dependent changes are checked against the inputs each agent received, and conflicting independent edits block assembly. QA reports are supplemental evidence and the final sandbox check still verifies startup. Tested overlap, dependency handoffs, owner-only inspection, conflict detection, and the older single-agent path. All 27 backend tests and the frontend production build passed.

Live run `64dd672a-1961-4796-a6a1-17347a4a413e` recruited Atlas, Pixel, and Scout through the ordinary approved-plan build API. Three isolated Codex sessions submitted a garden API, HTML interface, and QA check design in the same run. The integrated startup check passed in a fresh sandbox. The exported Git bundle matched the stored revision, and no run sandboxes remained. The live run used a fixture plan. Dependent handoff delivery was verified in the backend integration test.

Moved the local build from an open API request into an Alembic-backed queue. The worker uses an OS process lock and run-specific sandbox names. On restart it reconciles interrupted resources and allows a fresh retry. The prior source stays available for the same revision. Added regression coverage for queued and active cancellation, cleanup retry, and matching bundle bytes. Verified migration from `002` to `003` on isolated SQLite, all 25 backend tests, and a production frontend build.

Live local build `d760b163-b404-429a-86cb-f5f7d692f2d9` queued through the API while the worker was offline. Started the worker as a separate process. Codex built the synthetic site from a fixture plan, an independent sandbox passed the startup check, and the matching Git bundle exported. Neither run sandbox remained. Active cancellation and crash reconciliation were exercised with mocks.

Added Alembic revision `002` after finding public client privileges on the migration table. Revision `001` had enabled row-level security only for ORM tables. Applied the fix to hosted AgentHive and verified the administrative revision update. The Data API returned HTTP 401 for anonymous access and HTTP 403 for each of two signed-in test users. Both owners could still read their own synthetic projects and events. Added the metadata denial check to the Supabase smoke script. All 25 backend tests passed on a freshly migrated SQLite database.

The Brag walkthrough replaces explanatory slides with browser footage of the actual product. It captures a new synthetic replay project, the saved live QA recovery, and the three saved lab reports. A copied test database could display its history but could not run new assignments without worker credentials. The capture used a separately seeded test database for new assignments. The browser records real clicks and state changes. Hyperframes validates and renders the composition with English Kokoro narration.

The long-form product demo uses the challenge PDF for requirements and the project summary PDF for observed outcomes. AI wrote the storyboard and rendered the diagrams and English Kokoro narration. The first narration attempt failed when the Windows sandbox blocked the phonemizer's temporary DLL copy. The render was retried with approval. The film labels the attacks as isolated synthetic tests and presents the project workflow as an animation.

The workspace revision added a persisted expense workflow, input dispatch events, attempt history and structured evidence drawers. An initial refresh implementation advanced the event cursor before a multi-page read finished. The updated client commits the cursor after the batch succeeds. The first browser assertion matched both timeline summaries and the ranking drawer. Scoping it to the dialog verified the intended interaction. Checked the production build, synthetic replay delivery, replacement and decline paths, file handoffs, verifier inputs and phone navigation. This pass used replay for behavior checks.

| Stage | AI contribution and decisions | Corrections or verification |
| --- | --- | --- |
| Planning | Read all eight product Markdown files and converted the build order into milestones. | Preserved the 24-hour scope and Docker-free choice. The TRD records that earlier planning had proposed 48 hours and default Docker. |
| Setup | Found a documentation-only directory. No authorized model or Supabase test credentials were present in the environment. | Keep local data synthetic and distinguish replay from model-backed sessions. Verify Box Yard separately before considering an adapter. |
| Tooling | Initially used npm before the project package manager was specified. | Switched to pnpm, removed the npm lockfile, and moved this log and the task plan into `docs/`. |
| Execution | Inspected the pinned Box Yard source and used the structured provider for assignments, recruitment and tool calls. | Rejected Box Yard's bypassed local worker sandbox. Later found the existing Ollama installation and added its structured output API as an explicit live provider. |
| Verification | Implemented the reviewed starter, independent HTTP checks and constrained contribution schemas. | Corrected Windows scratch-directory permissions and shortened a case ID that failed its own schema. Reran the three lab services. |
| Delivery | Added a verified Git bundle and a clean export test. | The initial bundle omitted the HEAD reference, so a fresh clone could not check out the working tree. Included HEAD and verified the cloned acceptance suite. |
| Frontend | Generated shadcn primitives and integrated Aceternity's Meteors source. | Replaced randomized timing with deterministic, low-opacity streaks and disabled effects on narrow windows, hidden tabs and reduced-motion settings. Added explicit form submit button types. |
| Dependency review | The initial pnpm audit flagged the older Next.js baseline. | Upgraded dependencies before starting the browser verification server. |
| Live QA | Gemma produced three attributable artifacts, but its first QA suite omitted required fields and used a deletion reference across two isolated cases. | Independent verification correctly blocked delivery. Added a typed QA fixture design compiled into executable cases and a scoped replacement path that preserves verified lead and frontend artifacts. |
| Live recovery | Ran the replacement from the same blocked synthetic project using the installed `gemma3:4b` model. | A new QA agent passed the independent suite. Verified the resulting Git bundle and ran both submitted cases from a clean clone. |
| Windows build | The first updated pnpm install skipped the large matching Windows compiler archive. The build then selected an older compiler from the earlier install. | Downloaded the compiler from the npm registry, checked its SHA-512 integrity against the frozen lockfile, and installed the matching package into the local pnpm dependency tree. The updated production dependency audit reported zero advisories. |
| Browser verification | Exercised the built interface from brief creation through preview, bundle download and all three security lab rows using headless Edge. | Confirmed ₹200.00 for December, then ₹79.50 after deletion. Checked reduced motion and viewport widths of 390, 768, and 1440 pixels. |
| Submission evidence | Captured the actual live project history, fresh lab runs, and a project stopped during recruitment. Rendered the design and results summary from the Markdown evidence. | Verified that the recording is an 85-second H.264 video and that the summary is a single A4 page. |

The headless Codex pilot separates Docker access into a local broker. An initial design risk was cancelling a Docker create call before cleanup could see the resulting container. The broker waits for the bounded creation call before enumerating job resources. Regression checks cover request idempotency, cancellation, late verdict rejection and source publication. The frontend built successfully, and local Ollama returned a Responses API result from qwen3:8b. The worker container could not be exercised here because Docker Desktop was unavailable.

## General web-app release planning

Added 19 individually verifiable goals to the active implementation plan, covering general briefs, remote coding, durable handoffs, independent checks, and preview before download. Corrected the earlier expense-only acceptance assumption by requiring independent portfolio and booking runs. The existing M0–M5 history was preserved. Each new goal starts open and calls for a progress message with its verification evidence when achieved.

Implemented model-generated web plans through the existing Ollama or OpenAI-compatible transport. Added schema and dependency validation, owner-scoped edits and revision approval, and a project view that displays skills, prerequisites, and checks. Kept generic plans out of the legacy expense executor. Added a read-only hosted-profile preflight and confirmed it reports absent settings by name with live providers marked untested.

The first live planner run produced a static portfolio plan, then the booking request returned a planning error. Reduced the requested plan size and surfaced model timeouts separately. Verified the historical expense fallback by removing a recorded workflow in the isolated test, retrieving its evidence, and downloading and cloning the accepted bundle.

A second live model supplied invalid task references. Updated the planner to sort valid dependencies, reject broken references and cycles, and ask for one schema correction. A mocked model test verifies that a malformed graph can be replaced by a valid graph in the same request.

Live Qwen then returned a valid SQLite booking plan and explained why native SwiftUI is unsupported. The booking plan also suggested login and deployment beyond the brief. Tightened the planner instructions to avoid those additions unless needed.

## Supabase connection setup

Installed the Supabase plugin and pinned CLI 2.84.2 after the latest CLI stalled while linking its Windows package. Initialized the repository-level Supabase config and created ignored local env files containing the project's public settings. Added a Supabase-only profile so Auth and project state can be tested with builds disabled. The hosted Auth health endpoint returned HTTP 200. The local regression confirmed that a draft stays readable and a disabled build cannot dispatch. CLI sign-in, linking, schema inspection, and hosted migration approval remain pending.

Confirmed CLI sign-in and linked the workspace. The direct database hostname failed to resolve, but the Session pooler accepted the configured password. A read-only connection found an empty public schema, a Supabase Auth schema, and the Realtime publication with no public tables enrolled. No migration or seed was run.

After the user approved the migration, applied Alembic revision `001` through the verified Session pooler. A read-only audit confirmed all 13 application tables, row-level security, both authenticated owner-read policies, and Realtime enrollment for `public.events`. Synthetic accounts and seed data are separate from this migration.

Seeded 15 synthetic marketplace versions after approval. The Supabase-only preflight passed configuration alignment, Postgres connectivity, migration level, and registry readiness. Added a two-account smoke test using the same Supabase JavaScript SDK as the UI. It checks actual owner and cross-owner reads through FastAPI, the Data API, Realtime, and event catch-up after a saved sequence. The live smoke test awaits the two confirmed test accounts.

Ran the approved smoke test with two confirmed hosted users. Sign-in and cross-owner isolation passed through FastAPI and the Data API. The initial 10-second Realtime observation received one of two owner events. Added a longer bounded observation and a way to reuse the same drafts. The rerun delivered both expected owner events, observed no cross-owner event, and confirmed that the event-sequence catch-up returned both owners' new events.

The live Upstash verifier reached the Box API. Listing Boxes succeeded and returned zero Boxes. Creation returned HTTP 403 with a paid-plan requirement. No Box was created and the remote harness did not run. Headless Codex on Upstash remains unverified.

Ran the exact brief “Build me a student attendance system” through Qwen on local Ollama. The planner returned a valid Python/SQLite plan covering storage, attendance APIs, the marking interface, and reports. Added attendance as a general-runtime smoke scenario with explicit acceptance checks. The model plan included no QA assignment, so the runtime acceptance scenario still requires independent verification. The checkout has no local Docker CLI and no Upstash Box creation access.

Added approval-gated source drafts to the general web flow. Static and standard-library Python drafts can be generated by the configured live model, inspected as text, and saved by digest with planned-task attribution. The draft path does not execute generated code or claim marketplace-agent attribution. Added an optional Docker readiness check using the existing broker primitives, an internal network, and a separate HTTP checker. Readiness is one smoke check. The complete acceptance suite, runner hookup, preview, and export remain open.

Live local Qwen generated a validated student attendance draft with `app.py`, `index.html`, `script.js`, and `style.css`. Separate API tests checked approval, persistence, owner access, and invalidation after a plan edit. Frontend typecheck and the mocked Docker probe passed. No generated file was executed.

Expanded the roadmap from the hackathon baseline to hosted AgentHive. Recorded runtime profiles, durable execution and private artifact storage, deployment of AgentHive itself, and publishing generated projects as release milestones. The user chose to deploy AgentHive itself first so users can sign in, build, preview, and export. Retained attendance as an acceptance project for the general runtime.

## Unified sandbox migration

Removed the legacy Docker Desktop broker, web draft readiness probe and coding pilot UI. Added a common sandbox lifecycle with a local Docker Sandboxes adapter and a remote Upstash Box adapter. Reused the reviewed expense verifier through both adapters. Kept generated source execution out of this migration because the durable scheduler, artifact assembly and acceptance contract are still pending.

The first isolated test run used a fresh SQLite file without applying migrations. Applied the existing migrations to a fresh isolated test database for the rerun. Provider tests use synthetic fixtures. Live provider checks are tracked separately from mocked results.

Windows rejected writes in the temporary directories created by two provider tests. Switched those tests to the existing workspace scratch helper. All 17 backend tests passed after migrating a fresh SQLite database. Frontend typecheck and production build passed. The Docker Sandboxes smoke command reported that `sbx` was missing. No Upstash Box was created.

## Local single-agent build

WinGet found no applicable installer. Installed Docker Sandboxes 0.57.0 from Docker's signed Windows MSI after checking the release digest. The CLI starts and requires Docker account sign-in. Added an approval-gated Codex build, startup check in a fresh workspace, and an owner-scoped Git bundle export. The fixture bundle test uses a checkout with newline conversion disabled to compare the saved bytes. Mocked runs cover static and Python. Live OAuth, project acceptance tests and interactive previews remain open.

Disabled SSH agent forwarding, restarted the daemon and initialized the missing network policy to deny outbound access by default. The local smoke test passed sandbox creation, file transfer, Python execution and cleanup. Confirmed an OpenAI service credential exists in the host store without reading its value. All 19 backend tests and the frontend typecheck and production build passed.

The initial live field-journal request failed to produce an accepted source snapshot. Made the allowed file extensions explicit and gave source validation its own failure message. The synthetic static field journal then passed the real Codex turn, the independent startup check and a bundle clone that matched the saved source bytes. Project `f2047627-8c7e-464d-9c0b-38f46e4dcd0d` was recorded with fixture plan input through the normal API.

The synthetic Python museum inventory also passed the real Codex turn, the fresh-sandbox startup check and the bundle clone byte comparison. Project `98929ed1-ef75-4935-a8df-7a2431332a92` used a fixture plan through the normal API.

Separate fixture checks found three entries and filter controls in the journal HTML and confirmed that the inventory API returned JSON records from `GET /items` in another fresh sandbox. The local sandbox list was empty after the checks. The journal filter was not exercised in a browser.

## Extensible agent and application toolchains

Moved build commands and checks into a shared profile catalog consumed by the planner, sandbox runner and project UI. Added Node web and CLI profiles and a standard-library Python CLI profile. A deployment operator can add profiles with pinned Docker Sandboxes mixins, while project users can pick from the available profiles in the brief. Profile digests tie new plans to the configured build contract. Marketplace publishing is separate.

The first Node bootstrap incorrectly limited the Node archive to 48 MiB. Both public archive integrity values matched after downloading the complete package, and the Node archive measured 51,256,249 bytes. Raised the bounded download limit to 64 MiB. A live sandbox reported Node.js 22.22.0 and pnpm 10.15.0, installed a locked npm dependency with lifecycle scripts disabled, and passed the build and HTTP startup after outbound access was denied. All 22 backend tests and the frontend production build passed.

A live Codex turn built a synthetic Next.js agent dashboard through the approved-plan API. The fresh sandbox installed the recorded lockfile, ran the production build without outbound networking and passed the HTTP startup check. The six-file Git bundle cloned byte-for-byte against the saved revision. Project `07562f0d-24bf-4438-a4a5-d2ff357f61e9`, source digest `4c101ed3cac4ba8937dfe1f68fb33268d6dbed61c5f1d9aa126c7079dac17b52`. The test supplied the plan as a fixture.

## User-owned local Codex and Yarn

Added an owner-only Codex connection prompt backed by the Docker Sandboxes browser OAuth command. Docker scopes the credential to the local OS account, so this path is limited to the single-user lab. Codex-powered planning runs in a mountless workspace in read-only mode. A live turn using the existing local connection returned a four-task synthetic Vue/Yarn plan. Starting and deduplicating the OAuth flow and denying other accounts were tested with mocks. Fresh interactive sign-in and hosted authorization still need verification.

Added pinned Yarn 4.9.4 profiles for web and CLI projects. Verified the installer digest against npm metadata and added a regression for retaining the required lockfile. The first smoke installed dependencies but the Windows console failed to print Yarn’s Unicode output. The next run passed immutable installation and the offline build, but Vite’s default bind failed the IPv4 startup check. The final run explicitly bound Vite to IPv4 and passed lock generation, immutable installation, offline build, HTTP startup and sandbox cleanup. This smoke used a synthetic Vue fixture.

All 25 backend tests, frontend typecheck and the production build passed. The production build needed a retry outside the workspace sandbox after its TypeScript subprocess received `EPERM`.
