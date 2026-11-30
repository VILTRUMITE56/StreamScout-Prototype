# StreamScout implementation handoff

## Activated export increment, 26 November 2026

The current local app at `http://127.0.0.1:8765/` has loaded bounded metadata, analysis scratch/progress, export retrieval/probe telemetry, and same-session duplicate export reuse. Its prior ready session, one section, three completed jobs, and 972,960,412-byte successful MP4 survived the controlled restart. A one-byte HTTP range request returned 206; a live repeat export request returned the existing successful job without scheduling work. Backend suite: 74 passed; Ruff: passed; frontend build: passed. The one-time restart snapshot was removed. The 20:27 1080p export's 39:48.203 total was dominated by 25:25.141 encoding, with 14:22.016 acquisition. No same-quality first-export speedup has been demonstrated. Next work should measure original-source encode quality against faster preset candidates and complete P0-2 source-boundary and P0-4 process-lifetime gates before adopting a faster media path.

## Pending activation, 26 November 2026

The latest source adds bounded metadata capture, a safe local-certificate error, certificate health in `doctor`, a tested explicit certifi pin, a 1.5 GB observed analysis-download cap that subtracts existing session scratch, unique attempt cleanup, and analysis stage progress in Jobs. Backend suite: 73 passed; Ruff: passed; frontend build: passed. A live inspection through the new metadata path succeeded. The installed certifi CA file was corrupt and was repaired from the matching local uv cache; the currently running app then successfully reinspected the user's failed video. An export job `b9ea5375-2025-496e-b20c-702c7ae04ac7` is running in the old backend process. **Do not restart or discard this session while that job is active.** Inspect job state before activation. The static frontend build may already be served, but backend progress/storage behavior only applies after restart and to newly started jobs. No equal-quality download speed improvement has been measured in this increment.

## Latest implementation, 26 November 2026

P0-5 audio frame/bin ownership and exact decoded-sample coverage, P0-6 staged sidecar recovery and 2 GiB export free-space floor, a P0-4 reset guard against deleting work while the worker remains alive, and P0-7 streamed API body enforcement were added. Backend: 67 tests passed; Ruff passed. Read the dated evidence in `OPTIMIZATION_PLAN.md` before claiming a gate complete. The 2 GiB floor is not a peak-size reservation. Do not discard the user's completed MP4s. A fresh app is running at `http://127.0.0.1:8765/`; `/health` and `/` returned 200 and its in-memory session/job list is empty. The earlier 22:04 Best available YouTube export was never verified to succeed after the tail-context change, so reproduce it only with an authorized source and ample disk space. Next priorities remain Windows descendant ownership, peak disk budgeting, transport/resource limits, immutable export plans, and measured same-quality retrieval experiments.
Date: 2026-11-25. The audit initially produced five Markdown deliverables. Implementation has now begun; inspect the current source and OPTIMIZATION_PLAN.md progress before continuing.

## Read first
1. AGENTS.md and current git status. Existing project files are largely untracked; preserve them. Do not reset/clean the workspace or assume the repository has a usable committed baseline.
2. AUDIT_REPORT.md: evidence classes, exact function anchors and confirmed defects.
3. DOWNLOAD_OPTIMIZATION.md: current downloader behavior and conditional strategies.
4. OPTIMIZATION_PLAN.md: ordered tasks, dependencies and acceptance.
5. TESTING_PLAN.md, then relevant StreamScout_SRS.md sections 6–10 and AT-01–AT-20.

The user's priority is faster trustworthy MP4 export. Preserve the local React/FastAPI/yt-dlp/FFmpeg architecture, one heavy worker, CPU baseline and selected quality. No AI models, paid services, new distributed infrastructure or broad UI rewrite.

## Start with these bounded tasks
- P0-1: A basic publication gate is now implemented in `media.py: validate_output, verify_decode`; the 48 kHz stereo AAC-LC encode flags are set. Existing artifact `<local-export-path>` remains preserved and is rejected by the new duration check (1409.533333 seconds versus 1427 planned). Verify actual source-time start/end and CFR under P0-2; short decode samples alone do not prove complete content health. An already-running app must be restarted to load source changes, after inspecting active jobs.
- P0-3: The first timing slice now records acquisition, encoding, validation, publication, total and queue wait for successful exports, with a Jobs UI breakdown. Acquisition includes yt-dlp extraction, transfer and source probe; it is not network-only time. Add failure timings and separate extraction/network accounting before choosing a downloader strategy. The historical export still has no stage timings.
- A new 60-second Best available Twitch export measured 89.234 s acquisition and 64.547 s encoding, total 154.343 s, with one 1080p60 HLS format. See DOWNLOAD_OPTIMIZATION.md for conditions; no wire-byte measurement was made. A 360p pixel-aspect regression was found and fixed in source, but a live 360p export after that fix is still unverified. Do not raise fragment threads blindly: the section path uses FFmpegFD. A faster x264 preset was explored only on short second-generation samples and was not adopted.
- P0-2: Implement source-to-local timestamp mapping and exact trimming plus output normalization; do not “fix” short files by changing planned bounds, padding frozen footage or silently omitting intervals.
- P0-4/5/6/7: Fix IPC/process cleanup, scoring tails, disk/publication and transport guards before aggressive performance work.
- Then follow P1 and P2 tasks in order. Do one reviewable unit at a time; stop adding optimizations when the current unit has not passed its gate.

For each task provide a brief report: finding IDs, files/functions changed, test commands/results, measurements, remaining limits and next task. Update milestone status only when its full exit checks pass. Never turn an observed failure into an unverified success claim.

## Practical implementation rules
- Re-read current code; line numbers may drift. Exact functions are supplied in the audit.
- Preserve numeric range snapshots already copied by start_export; extend with verified formats, plan identity, source facts and storage estimate.
- Installed yt-dlp chooses FFmpeg for supported sections. Do not add -N 8 and call exports parallelized. Analysis already requests eight native fragments.
- Acquisition normally stream-copies; the application then encodes once. Do not enable force-keyframes and retain the second encode.
- SRS explicitly chooses normalized output. Generic stream-copy or smart-render paths require separate approval and exact accuracy evidence; same resolution alone is insufficient.
- Keep download tickets/native attachments; old response.blob() buffering has already been removed. Validate file availability before handing off and do not claim the browser finished based on link.click.
- Preserve short-lived signed transport URLs inside the trusted worker boundary. Cache sanitized facts only with expiry/source checks; disable unsupported retrieval rather than attempting whole-source fallback.
- Metadata and native transport need separate validation: approving a YouTube/Twitch input URL does not validate every redirect/manifest target.
- Do not add long-lived project persistence. SRS FR-21 says backend restart creates a fresh session; .tools/restore_live_session.py was a temporary operational helper, not the production lifecycle.
- Respect configured output/work roots and Windows known folders. Never weaken download containment to make a restored stale path accessible.
- Before any live-app restart, inspect active jobs and avoid interrupting an export. Source changes alone do not update an already-running service; make activation explicit in an implementation handoff.
- Raw media subprocess logs may contain signed URLs. Capture bounded redacted diagnostics, not complete command lines or raw stderr.
- A09 can be fixed without platform traffic: score_bins currently raises StatisticsError at final lengths 160–319. Keep algorithm weights/coverage unchanged and validate the partial-bin policy.
- The synthetic 120-second scoring median was 0.1554 s. It does not establish eight-hour throughput, peak RAM or end-to-end performance; do not optimize Python arithmetic before measuring its total share.
- No current visual pipeline exists to optimize. Implement future bounded visual enrichment only after audio/capability gates.

## Definition of done per optimization
Tests demonstrate correct boundaries, duration, audio/video contract, failure behavior, cancellation and preservation of published files. Paired measurements use identical source formats/ranges and identify the stage improved. If speed does not improve or failures rise, retain the baseline and report the result. Do not lower quality, hide errors or report file growth as network throughput.

The audit did not run a live benchmark, install packages, restart the app or delete files. After the audit, the P0-1 source change and focused tests were added; see OPTIMIZATION_PLAN.md for the dated implementation status. The five reports are planning artifacts, not an assertion that the full project is finished.

## Latest implementation note, 25 November 2026

The source now passes a direct live five-second 360p export after square-pixel normalization. The resulting MP4 is 640x360, 5.000 seconds, H.264/AAC, 327,366 bytes; acquisition was 45.109 seconds and encoding was 1.359 seconds. Backend suite: 28 passed; Ruff: passed. `analysis.py: score_bins` also fixes the 160 to 319 sample tail crash and bounds level history, with a regression test. The current web service has an active analysis job and still needs a controlled restart to load these changes. Preserve its session and completed jobs; do not interrupt the active job solely to activate the update. P0-2 timestamp correctness and the longer-export shortfall remain open.

The result-queue deadlock in `backend/src/streamscout/jobs/supervisor.py: _monitor` is now fixed in source: the parent drains the result while the worker lives. A 2 MB spawned-worker regression and the full 29-test backend suite passed. This does not complete the broader P0-4 process/cancellation gate. The app restarted after its analysis finished, preserving the session and prior jobs. A 60-second 360p export through the app is in progress; check job 8f2602dc-0492-4079-b199-6fa85d414d21 before concluding the pixel-aspect issue is fixed end to end.

The app-driven 60-second 360p retry succeeded after the Windows multiprocessing-safe restart script fix. Job `81d6d2c2-0ead-46f6-9868-ca4ea8aee489` produced a 6,999,918-byte MP4 in 21.953 seconds (16.094 seconds acquisition, 5.578 seconds encoding). The download endpoint served a 1,024-byte range with HTTP 206, `video/mp4`, and attachment headers. The first post-restart retry failed `WORKER_EXITED` because the temporary restore script was not import-safe; that script is now guarded and the failure is preserved in job history. The service remains at http://127.0.0.1:8765. Do not claim an equal-quality speedup from comparing 360p to the earlier Best available run.

P0-2 is partly implemented in source as of 25 November 2026. `media.py` now applies explicit A/V trim and nominal rational CFR, rejects known late starts and short video/audio spans before encode, and records FPS origin. Synthetic keyframe-preroll, nonzero-PTS, AAC pulse and 30000/1001 fps fixtures pass; backend suite 40 passed, Ruff passed. Independent source-to-local PTS proof, discontinuity handling, complete CFR frame-timestamp checks and live authorized boundary validation remain open. The active export job must finish before restarting the web service to load this change.

The new immutable `AcquiredSection` carries requested source bounds and local origin; the MP4 sidecar records the mapping basis and explicitly marks source continuity unverified. The synthetic continuous-source fixture supports this mapping, but it must not be presented as independent live HLS proof. The 40-test backend suite and Ruff pass after the contract change.

Retrieval failure handling has a tested increment: bounded safe FFmpeg error classification, one overall deadline, no whole-range retry after temporary file growth, and protocol-gated HLS segment retry (`seg_max_retry=2`). A local HLS server returned one 503 then succeeded on the second segment request; a public five-second Twitch smoke range succeeded. Backend suite 55 passed, Ruff passed. No partial resume exists. The old 750 MB failure cannot be diagnosed retrospectively because its child log was not retained. The active web app has a user export running and must finish before restart; do not kill it to activate this code.

New incident: the first 22:04 YouTube 1440p60 export downloaded about 1.49 GB and failed the acquired-span gate. The exact shortfall was not recorded. A 10-second same-start acquisition passed. Source now requests at most 2 seconds of tail context, clamped to inspected source duration, then trims exactly to the selected end; failure text reports measured/required stream duration. Backend suite 59 passed, Ruff passed. Do not claim the live long-range issue resolved until a new full export passes. A user retry is currently active in the previous service process; leave it running unless the user requests cancellation.


## Current handoff, 26 November 2026

The web app at `http://127.0.0.1:8765/` is running the new selectable CPU encoding profiles. An idle restart restored the ready session, one selected section, and three completed jobs. The default is `faster` (`libx264` preset faster, CRF 18); the old `fast`/CRF 20 output is available as `standard`. Old sidecars without an `encode_profile` are treated as `standard` for completed-export reuse. Backend suite: 75 passed; Ruff passed; frontend build passed. No full-duration, same-format A/B result exists yet. See `DOWNLOAD_OPTIMIZATION.md` for three paired eight-second original-source comparisons and the output-size tradeoff.

Do not assume the separate acquisition stage has been optimized away. A direct-file single-pass yt-dlp/FFmpegFD prototype matched all 480 frames and output checks in three short YouTube windows, but stdout piping yielded shifted/preroll content. Production adoption needs an owned direct-file implementation with exact source format and FPS, robust progress/cancellation, disk reserve and cleanup, HLS/Twitch and non-60fps fixture tests, long-range failure checks, and a verified source-time mapping. Keep the existing two-stage path until those gates pass. Avoid forcing H.264 source selection based on one uncontrolled network trial. Do not remove the user's completed output files or change the live session for benchmarking.


## Active export and pending activation, 27 November 2026

Source includes the guarded CONNECT proxy, strict nonzero proxy-traffic checks, FFmpeg protocol allowlists, exact direct dependency pins, owned output staging, bounded media/metadata/progress output, Windows worker Job Object, export storage estimates and CFR packet validation. Full backend suite: 95 passed; Ruff passed. Isolated five-second YouTube/Twitch exports passed with the proxy and corrected FFmpeg allowlist. The web app still has a user export running under its earlier process; do not restart or cancel it. Once terminal, snapshot the current session and jobs, restart the loopback app with the import-safe `.tools/restore_live_session.py`, verify existing MP4 download range access, and remove only the temporary snapshot. P0-2/4/6/7 remain partially open as documented in OPTIMIZATION_PLAN.md; do not label them complete from the smoke checks.


## Current handoff, 27 November 2026, after idle restart

The app is running at http://127.0.0.1:8765/ (local process at handoff). Session d373832a-56c0-474e-928c-7fea91d9ff02, one section and five jobs survived the restart; its published 666,469,405-byte MP4 still serves a one-byte HTTP Range with 206. Two export jobs failed `INSUFFICIENT_STORAGE` before acquisition. The selected 29m39s Best available range needs a conservative 12.36 GiB free under the two-copy-plus-reserve policy, versus 12.31 GiB observed on C:. The new per-section export-capacity API and UI show this estimate; a lower resolution may fit. The temporary restart snapshot and isolated smoke media were removed. Backend suite: 102 passed, Ruff passed, frontend build passed; focused tests after taskkill-output cleanup: 33 passed.

P0-7 now also clears inherited `NO_PROXY` and alternate proxy settings in yt-dlp child environments and bounds FFmpeg decode-check output. Metadata-only inspection and an isolated five-second Twitch 360p export passed with the final child proxy settings; the MP4 was 583,762 bytes, 14.204 seconds total. Still open: hostile manifest/redirect fixtures, proof that every child network path uses the guard, and a controlled long-range benchmark. P0-2 source-time continuity, P0-4 reset/cancel races, and P0-6 durable stage ownership/capacity fault tests remain open. Do not claim P0-7 or the full P0 set complete.

Additional P0-7 regression: a child HTTP client attempted a synthetic private fragment URL with `NO_PROXY=*`; the proxy rejected it and the private listener saw no connection. Full suite: 102 passed. The remaining hostile-manifest and all-child-path proof still applies.


## Output location change, 27 November 2026

The user requested `<previous-output-folder>` for StreamScout MP4 outputs. `storage/config.py: select_storage_roots` now uses that exact Windows default and fails startup if unwritable rather than silently falling back to C:. Eight previously completed MP4s and eight sidecars were copied and size checked on D:, with original C: copies preserved. After the active job finished, an idle restart restored the same session, two sections and six jobs, remapping both successful job results to D:. The running service is at http://127.0.0.1:8765/ (local process at handoff); both MP4 download endpoints returned HTTP 206. The browser Download MP4 action creates a separate copy wherever the browser is configured to save downloads. Backend 104 passed, Ruff passed, frontend build passed.


## Output correction, 29 November 2026

The user corrected the requested saved-MP4 root to `D:\Downloads` (the folder visible in their screenshot). `storage/config.py`, its focused tests, UI wording, README, SRS and implementation design now use it. `<previous-output-folder>` was absent at inspection, so do not claim its prior files were migrated. A direct writable-root check returned `D:\Downloads`. The local service was not running during this change; the new root takes effect on next launch. Focused tests: 2 passed; Ruff and frontend build passed.


## P0-4 worker startup and publication race, 29 November 2026

`backend/src/streamscout/jobs/supervisor.py: _start_next` now turns a worker spawn failure into a terminal `WORKER_START_FAILED` job, clears the active slot and keeps later submissions usable. `_monitor` retains a confirmed successful export result when a Cancel request races with result delivery, so a published MP4 does not lose its download link. Focused regressions cover both paths; the full backend suite passed 106 tests and Ruff passed. This is a P0-4 increment, not completion: cooperative cancellation and reset at every acquisition/encode/publication boundary, process and IPC handle cleanup, and real Windows process-tree failure cases remain to be proved. The local web app was not running during this change; no user output was touched.


## P0-4 spawned cancellation and reset preservation, 29 November 2026

A real Windows spawned-worker regression now sends a cancel event through `JobSupervisor.cancel` and verifies that the monitor reaches `cancelled`, clears the active slot, and leaves no live worker. An API reset regression simulates shutdown reporting `CLEANUP_PENDING`: the partial session file and published MP4 remain intact; a retry then removes only the owned temporary session directory. Full backend suite: 108 passed; Ruff passed. These tests cover the worker control path and reset guard, not FFmpeg/yt-dlp cancellation at every stage or IPC/process handle lifetime under repeated jobs. P0-4 remains open. The local app was not running and no user outputs were changed.


## P0-4 cooperative media cancellation, 29 November 2026

The worker cancel event now reaches metadata extraction, audio retrieval and decode, section retrieval, and FFmpeg encoding. Retrieval polls the event and interrupts retry backoff; encoding polls it within 250 ms and stops its child; export checks again before validation and before publication. Isolated child-process tests verify cancellation during active retrieval and encoding leaves each child stopped; a metadata extractor cancellation test passes. The full backend suite passed 111 tests and Ruff passed. The live app was left running with its user analysis job untouched; that job later succeeded. This advances P0-4 but does not close it: validation subprocesses still rely on forced worker termination, reset is still synchronous, and repeated-job IPC/process handle cleanup plus real end-to-end FFmpeg/yt-dlp reset races remain unproved. Do not mark P0-4 complete.


## P0-4 gate closure, 29 November 2026

P0-4 is closed against its planned worker-lifecycle checks. Cooperative cancellation reaches metadata, analysis decoding, yt-dlp retrieval, FFmpeg encoding, and pre-publication validation; forced termination remains the fallback. Isolated live-tool checks cancelled public Twitch yt-dlp retrieval after two seconds (`CANCELLED`, zero temporary files) and an actual FFmpeg encode after one second (`CANCELLED`). A cancelled frame-timestamp validator stops its child. A publication/cancel race retains the successful MP4 result. Spawn failure and an abrupt worker crash become terminal jobs. The parent drains a 2 MB result before worker exit, and a three-job regression verifies IPC queues and process handles close. A Windows Job Object test verifies a worker descendant dies on worker exit; taskkill failure falls back to worker kill. Reset now returns 202 promptly, exposes closing/reset-error state with retry, prevents overlapping cleanup, and waits for worker, monitor, and stop helper before removing owned temporary files. An API test with a real spawned writer verifies deletion occurs only after that worker exits and published MP4 remains. Full backend suite: 116 passed; Ruff and frontend build passed. The service was restarted idle with its session and five terminal jobs preserved; `/` returned 200. Remaining long-duration and hostile-source stress testing belongs to release verification, not a known P0-4 implementation gap. Continue with P0-2 source-time correctness, P0-6 storage crash cases, and P0-7 transport coverage before adopting the faster download strategy.

## P0-6 follow-up, 29 November 2026

Owned output stages with a valid prepared sidecar and no published MP4 are now pruned after the seven-day retention period. Stages associated with a published MP4, malformed sidecar, unknown file or recent activity are preserved. A disk-full fault injected during sidecar writing leaves no published media or partial sidecar. `backend/tests/test_publication.py`: 9 passed; backend suite: 118 passed; Ruff: passed. The local service was not running and no user output was changed. P0-6 is not complete; next verify durable attempt ownership, capacity accounting, and crash/disk failures at more publication boundaries. Then continue P0-2 and P0-7 proof gates.

### P0-6 acquisition/capacity follow-up, 29 November 2026

Ambiguous section retrieval now deletes its attempt-prefixed scratch, including partial files. After acquisition, export checks available output-volume space against one estimated output copy plus the 2 GiB reserve before encoding; on failure it deletes the acquired source. Focused tests: 38 passed; full suite: 120 passed; Ruff: passed. The service was not running. This is not a hard capacity reservation. Next P0-6 work is durable attempt ownership and broader failure injection, then P0-2 source-time and P0-7 transport gates.

### P0-6 durable marker, 30 November 2026

Staging now writes an fsynced JSON marker with schema, stage ID, creation time and worker attempt ID. `owned_stage_dir` validates it and still accepts legacy plain-name markers. A marker fsync failure cleans the empty stage and returns a structured write error. Focused tests: 21 passed; backend suite: 122 passed; Ruff: passed. The service had no jobs or session before restart; the updated app is now running at `http://127.0.0.1:8765/`, with `/health` and `/` returning 200. P0-6 still needs capacity coordination and more crash/disk fault tests; P0-2/P0-7 remain open.

### P0-6 instance and publication gates, 30 November 2026

The launcher now acquires an output-root-specific cross-process lock before startup recovery; a second live launcher returned `INSTANCE_RUNNING`, while the app at `http://127.0.0.1:8765/` remained healthy. Tests prove a competing process is refused and an abrupt holder exit releases the lock. Publication tests inject media-rename failure and a real subprocess crash immediately after media rename; completed MP4s survive and a prepared sidecar is reconciled after crash. Focused tests: 16 passed; full backend suite: 126 passed; Ruff: passed. The app was restarted while idle. No download speedup was measured. The user states source-range matching has been proven; do not spend the next increment reopening P0-2 without new contrary evidence. Continue with P0-7 hostile transport tests and measured equal-quality acquisition/encoding work. External programs can still consume disk despite the StreamScout instance lock, so retain free-space checks.
