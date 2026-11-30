# StreamScout agent instructions

These instructions apply to this repository and its descendants unless a more specific `AGENTS.md` applies. Follow system/developer instructions and the user's current request first. This file guides implementation; it does not authorize unrelated work, destructive operations, or external publication.

## Start here

1. Confirm the repository root and inspect `git status --short`. Preserve existing modifications and untracked files; they may be the user's only copy.
2. Read [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) to identify the requested milestone and its dependencies. Check `docs/milestones/` for evidence if it exists. Do not infer completion from directories, placeholders, or unchecked plans.
3. Read the relevant sections of [StreamScout_SRS.md](StreamScout_SRS.md) and [StreamScout_Implementation_Design.md](StreamScout_Implementation_Design.md) before changing behavior. Inspect existing code, manifests, scripts, and nearby tests before choosing an implementation.
4. State the intended outcome and relevant verification briefly, then do the authorized work. Resolve routine implementation choices independently; ask only when a material ambiguity or scope change cannot be resolved from the request and repository.

The repository was documentation-only when this file was introduced. Recheck the actual tree each time. Planned commands, files, tests, and entry points are not evidence that runnable software exists.

## Sources of truth

| Document | Authority |
|---|---|
| [StreamScout_SRS.md](StreamScout_SRS.md) | Product behavior, constraints, algorithm defaults, error semantics, resource limits and AT-01 through AT-20 acceptance criteria. |
| [StreamScout_Implementation_Design.md](StreamScout_Implementation_Design.md) | Component boundaries, module layout, process supervision, API implementation and setup design. |
| [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) | Milestone order, dependencies, deliverables, demos and completion gates. |
| [StreamScout_SRS_Review.md](StreamScout_SRS_Review.md) | Rationale and disposition of earlier requirements; background rather than a competing specification. |
| [Original SRS](docs/archive/StreamScout_SRS_v1.md) | Historical reference only; preserve unchanged. |

If these documents disagree, follow the current SRS for product behavior and document the inconsistency. An explicit user-directed change supersedes the previous baseline: update affected specifications and tests together. Do not silently weaken requirements to make an implementation or test pass. Keep numeric defaults in the SRS and application configuration rather than duplicating them throughout instructions.

## Product boundaries

- StreamScout selects longer source-footage sections for another clipping tool. It does not create final short clips or interpret entertainment value.
- Target Windows 11 x64, one local user and one temporary active session. CPU-only operation is required; the GPU is optional.
- Support completed public YouTube videos/archives and Twitch VODs within the SRS capability contract. No authenticated/private media, live capture, playlists, DRM workarounds or other platforms in this MVP.
- No local AI models, transcription, cloud AI, paid inference, default telemetry or hosted backend. Speech/laughter proxies, embedded/local previews and permanent project history remain deferred.
- Full compressed-audio analysis is allowed. Whole-source high-quality video must not become an implicit fallback for analysis, visual sampling or failed seeking. Deliberate full-source export is allowed only through the user's selected range.
- Preserve separate, combined and both export modes. Keep completed MP4s and provenance outside session cleanup.
- Describe measured activity honestly. Do not call heuristic scores probabilities, guarantee interesting footage, or promise eight-hour analysis in ten minutes.

## Work in verified increments

Implement the requested scope through the smallest useful vertical slice, using the development plan's dependencies. Do not automatically implement every remaining milestone when asked for one feature or fix.

Prove both platforms' audio and late-range retrieval in M03 before claiming platform feasibility. A metadata-only success is insufficient. M07 is the initial manual-export browser workflow; analysis and visual enrichment build on that foundation.

Keep changes focused. Avoid unrelated refactors, placeholder features, speculative infrastructure, and new dependencies that do not serve the current milestone. Continue independent useful work when an external source is unavailable, but keep its validation gate explicitly unmet.

When milestone work is completed or materially blocked, write or update `docs/milestones/Mxx.md` with:

- Implemented behavior and changed modules.
- Exact verification commands, outcomes and environment/tool versions where relevant.
- Artifact paths and measured values, clearly separated from estimates.
- Acceptance criteria satisfied, remaining failures/blockers and the next concrete step.
- Any baseline changes authorized by the task.

Update milestone checkboxes only for verified work. Do not invent commit IDs, timings, test results, network savings or completed gates. Routine small fixes do not require a new milestone report unless they change its evidence or status.

## Architecture and coding rules

- Use React/TypeScript/Vite for the frontend and Python/FastAPI/Pydantic for the backend. Reuse the planned layout; do not substitute Streamlit or a hosted service.
- Keep the API as the single writer of session state. Run CPU analysis and blocking media work in the supervised worker, not in route handlers or the API event loop.
- Use one heavy worker job at a time, bounded queues/buffers, typed IPC messages and attempt IDs. Do not introduce Redis, Celery, a database, multiple API workers or WebSockets without a demonstrated requirement and a documented design change.
- Separate source adapters, transport, media processing, pure analysis, grouping, export and storage. Do not expose raw extractor dictionaries or signed media URLs as frontend contracts.
- Use integer milliseconds and half-open source intervals. Keep sample indices/rational time bases where necessary; avoid accumulated floating-point timestamp drift.
- Implement the SRS detector formula and grouping rules exactly, with an algorithm/settings version. Calibration changes require updated fixtures and baseline documentation.
- Preserve stable candidate IDs, locked user edits and immutable accepted export plans. Late evidence must not silently move selections or alter queued outputs.
- Generate TypeScript API types from OpenAPI when the backend exists. Reject unknown fields and validate backend inputs even when the UI already checks them.
- Normalize and validate export media under the SRS codec/cut/sync contract. A matching file extension does not establish concat compatibility or accuracy.
- Use structured errors and bounded retries. Distinguish failed coverage, measured silence, unavailable optional visuals, cancellation and partial success.

## Security and filesystem safety

- Bind to loopback, enforce the launch token and exact Host/Origin rules, and keep built UI/API on the same origin. Localhost binding alone is not sufficient protection.
- Validate adapter inputs and media destinations, including redirects and manifest references. Disable unsafe/unverified retrieval strategies instead of exposing generic fetching or passing arbitrary URLs to tools.
- Invoke trusted executable paths with argument arrays and no shell. Ignore ambient downloader configuration/plugins; never accept browser-provided executable paths, filters, command flags or output templates.
- Never log credentials, launch tokens, cookies, signed URLs or raw secret-bearing command lines. Keep dependency updates explicit and tested.
- Resolve and verify ownership/containment before deleting temporary files. Stop owned processes first; reject junction/symlink/reparse escapes. Never broaden deletion to recover from a cleanup failure.
- Use separate working and output roots, collision-safe filenames and validated atomic publication. Preserve already published media across reset, cancellation, failure and restart.
- In PowerShell, prefer literal-path operations. Do not pipe computed filesystem paths into another shell for moving/deleting. Launch background services without visible windows unless interactive use is requested.

## Commands and dependencies

Use PowerShell from the repository root. Search with `rg`/`rg --files` when available. Inspect actual `package.json`, `pyproject.toml`, lockfiles and scripts before running commands. Read the setup section of the implementation design for the intended bootstrap sequence; do not run commands against nonexistent manifests.

Once the corresponding files and environments exist, the expected command shapes include:

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests
.\.venv\Scripts\python.exe -m ruff check backend
npm --prefix frontend run build
.\.venv\Scripts\python.exe -m streamscout doctor
```

Use the package's actual scripts for type checking, unit tests and browser tests; do not assume their names. Invoke the virtual environment's Python directly rather than changing PowerShell execution policy. Install locked dependencies reproducibly and never commit generated media, credentials, virtual environments or node modules.

Check current official documentation when selecting/updating platform tools or runtime versions. Keep yt-dlp, EJS and its JavaScript runtime compatible. Record tested versions; do not describe an untested latest release as supported. Do not fetch new solver scripts or plugins silently at runtime.

## Verification and handoff

Choose tests by changed behavior, not by file count:

| Change | Expected verification |
|---|---|
| Audio/scoring/grouping | Deterministic fixtures; chunk boundaries, gaps, rounding, split rules and whole-fixture equivalence. |
| Source/media transport | Controlled HTTP failures and range behavior; live platform smoke checks when platform support is affected. |
| API/state/events | Validation, revisions, idempotency, queue limits, cancellation and snapshot/replay races. |
| Export/storage | Decoded boundary/sync checks, overlaps, joins, sidecars, low disk, crash publication and preservation of completed files. |
| UI | Type/build checks and focused interaction tests; keyboard/error behavior for affected flows. |
| Windows supervision/security | Real Windows process-tree and filesystem checks; hostile input/Origin/Host cases. |
| Documentation only | Relevant links, scope consistency, identifiers and command prerequisites; application tests are unnecessary unless behavior changed. |

Run focused checks first and the broader required milestone checks before claiming completion. Do not repeat passing suites without a change or unresolved concern. A test fixture is not permission to expose local-file upload as a product feature. Keep live-platform tests separate from offline tests and report unrun checks explicitly.

Before finishing, inspect the resulting diff/status, preserve unrelated work and remove only temporary artifacts created by the task that are safe to remove. Do not commit, push, publish or change repository history merely to tidy the workspace; follow the user's requested workflow.

Report what changed, where it lives, what was verified and any remaining limitation. If work is blocked, identify the exact failing gate and evidence rather than claiming partial implementation is a completed milestone.
