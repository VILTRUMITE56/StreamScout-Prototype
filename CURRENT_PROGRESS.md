# StreamScout progress report

The entries below are dated development notes. For current setup, storage defaults, and supported workflows, use the [README](README.md). The latest portability and worker verification is in [M01](docs/milestones/M01.md) and [M05](docs/milestones/M05.md).


**Date:** 25 November 2026  
**Current result:** Runnable local prototype for inspection, basic audio analysis, manual/recommended range selection, and separate MP4 export. The complete 16-milestone SRS is not finished.

## Verified on this machine

- Python 3.12.15 in ignored `.tools/python`; backend virtual environment in `.venv`.
- Node 26.13.1, npm 11.20.0, React/Vite frontend build succeeds.
- FFmpeg/ffprobe 9.1 installed and accessible in ignored `.tools/bin`; H.264 and AAC encoders found. Deno 2.9.8, yt-dlp 2026.11.23, yt-dlp-ejs 0.8.0.
- `.\.venv\Scripts\python.exe -m pytest backend/tests -q`: 20 passed (one upstream TestClient deprecation warning).
- `python -m ruff check backend`: passed.
- `npm.cmd --prefix frontend run build`: passed.
- FastAPI TestClient: `/`, built asset, and `/health` returned HTTP 200. API tests cover token, Host/Origin rejection, manual section creation and stale revision rejection.
- Public-domain NASA YouTube video `l3QQQu7QLoM`: metadata inspection succeeded; a 10-second interval at 30 minutes was retrieved; `export_one` produced a 10.000-second H.264/AAC MP4 (968,979 bytes).
- Public Twitch VOD `2931942986`: metadata inspection succeeded; a 10-second interval at two hours was retrieved; `export_one` produced a separate MP4 (910,076 bytes). Twitch access can change as the VOD ages or expires.
- Twitch VOD `2938193982` (4:03:12): the running local app downloaded a full-duration audio track (ffprobe reported 14,592.697 seconds), completed analysis of 14,592,000 ms, and returned 11 audio-activity ranges. These ranges cover nearly the entire recording, so they are not selective highlights. The app now says so when recommendations cover at least 80% of the source.
- The same Twitch VOD produced 10.000-second H.264/AAC MP4s from a late range at both 360p and Best available through the local export function. Export jobs are listed after page refresh, a completed job has an authenticated MP4 download route, and stalled range retrieval stops after 90 seconds without file growth and retries once. Export jobs now report live downloaded bytes and transfer speed, FFmpeg encode time and percentage, then validation/publication stage. The full 23-minute Best available user selection was still exporting while the progress UI was implemented; it is not cancelled by the UI changes, and progress reporting requires the service to start the updated worker for new jobs.

The downloaded fixtures and tool binaries are under ignored `.tools/`; they are not application outputs or committed artifacts. Transfer byte counts and eight-hour performance were not measured. These ten-second checks do not satisfy the SRS's 60-second late-range or full audio coverage benchmarks.

## Milestone status

| Milestone | Status | Evidence or remaining gate |
|---|---|---|
| M01 Initialization | Partial | Build/tests work; reproducible backend lockfile and synthetic A/V fixtures remain. |
| M02 URL/metadata | Partial | Both platform adapters inspected public VODs; plugin isolation, complete error classification and formal capability reports remain. |
| M03 Media feasibility | Partial | Ten-second late ranges and exports on both platforms passed; 60-second probes, measured transfer, audio probe and safe transport validation remain. |
| M04 Local API | Partial | Token/Origin/Host/sections work; single-instance launcher, full idempotency, body streaming limits and generated API types remain. |
| M05 Jobs | Partial | Spawned single active worker, queue and cancellation scaffold exist; Windows Job Object ownership, async reset, retry/crash tests remain. |
| M06 Single export | Partial | One range exports on both platforms; precise cut/sync fixtures, immutable plan, disk reservation and crash recovery remain. |
| M07 Browser flow | Partial | Built React UI serves inspection/manual export and now restores export jobs after refresh and offers Download MP4 on success; automated browser test and full keyboard flow remain. |
| M08 Audio decoding | Partial | Chunked local PCM decoding exists; seek/recovery, memory benchmark and coverage tests remain. |
| M09 Scoring | Partial | Energy/peak baseline and a silence/activity test exist; full deterministic fixture matrix and edge handling remain. |
| M10 Recommendations | Partial | Long groups now split at the lowest-scoring bin in each 20–30 minute window and each resulting section has its own score; stable progressive frontiers and the evidence model remain. |
| M11 Live updates | Not started | UI polls; SSE replay/snapshot recovery is not implemented. |
| M12 Review controls | Partial | Manual ranges, candidate selection, editing and removal exist; presets, locked snapshots and a proper conflict UI remain. |
| M13 Visual analysis | Not started | No visual sampling or frame evidence. |
| M14 Multi-range export | Not started | Separate/combined/both plan and output modes remain. |
| M15 Hardening | Partial | Basic local API checks; media redirect/manifest validation, process-tree cancellation and fault-injection suite remain. |
| M16 Release verification | Not started | No one/eight-hour benchmarks, full AT-01–AT-20 run, clean-install validation or downstream importer test. |

No milestone is marked complete because each has unmet exit checks. The earlier [M01–M05 reports](docs/milestones/M01.md) record the initial foundation and should be read with this newer progress report.

## How to test the prototype

From `<checkout>` in PowerShell:

```powershell
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe -m streamscout doctor
.\.venv\Scripts\python.exe -m streamscout serve
```

The server opens `http://127.0.0.1:8765/`. The browser obtains a local token from the same-origin bootstrap endpoint. If automatic opening fails, use that plain address. Try a short manual range first, for example 00:30:00–00:30:10 on the NASA source, at 360p. **Save MP4** starts a background job; Jobs shows its state after refresh and provides **Download MP4** when it succeeds. The preferred persistent location is the user's Downloads/StreamScout folder; if the running process cannot write there, startup announces the repository's ignored `outputs/` fallback. The current server has access to the Windows default directories.

**Prototype limitations:** separate MP4 only, no visual evidence, no progressive candidate updates, no combined output, no exact-cut guarantee across all formats, and incomplete transport/security hardening. Source access is contingent on public platform availability. Do not expose the service beyond loopback. The backend uses a direct yt-dlp/FFmpeg strategy that still needs the SRS capability and destination checks before release.

## Recommended next implementation sequence

1. Complete M03's measured 60-second late-range and audio-access probes; isolate safe media transport and add exact capability flags.
2. Finish M05 process-tree ownership and async reset; verify the browser/API workflow with automated integration tests.
3. Build immutable export plans and precise timestamp fixtures, then progressive audio analysis and SSE.
4. Add review/edit controls, bounded visual evidence, combined/both modes, security fault tests, and release benchmarks.

The current app can be tested as a prototype, but completion of the project requires the remaining gates above.


## 27 November 2026 P0 gate status

The source now includes a Windows kill-on-close worker Job Object, bounded yt-dlp/ffprobe output, a bounded FFmpeg progress queue, controlled yt-dlp configuration/plugins/remote components/Deno, trusted FFmpeg path checks, an estimated peak-storage preflight and retrieval file-size ceiling, and validation of published stream starts. The full backend suite passed 86 tests and Ruff passed. These are increments toward P0-2/4/6/7, not gate completion. The unresolved transport-boundary, timestamp, cancellation, staging and capacity-display work is recorded in OPTIMIZATION_PLAN.md. The live app was restarted after the final retrieval-cap change, preserving its ready session, two sections, four terminal jobs, and both completed MP4 files.


Two isolated five-second exports with the final restricted extractor and local FFmpeg protocol settings passed: Twitch 360p (369,313 bytes, 9.860 s total) and YouTube 1080p (4,528,647 bytes, 22.844 s total). They did not alter the user's session. P0-7 still needs an enforced per-request remote destination/redirect boundary; the current checks are partial.


The guarded loopback transport proxy is implemented in source and verified on short YouTube/Twitch exports. Full backend suite: 94 passed; Ruff passed. This is a P0-7 increment, not completion. The running app still needs an idle restart to load the proxy; check active jobs first. The remaining gates and measured smoke timings are in OPTIMIZATION_PLAN.md.


The latest source adds a unique owned output staging directory with crash-sidecar reconciliation, strict nonzero proxy traffic checks, and exact direct dependency pins. Full backend suite: 95 passed; Ruff passed. The active user export is encoding; the running web service still uses its previous source and must remain untouched until the job is terminal. P0-6 still lacks abandoned-stage cleanup and full peak storage reservation; P0-7 still needs a controlled hostile redirect/HLS failure suite and proof for every network path.


27 November update: The previous user export finished; one 666,469,405-byte MP4 is published. Two Best available attempts failed the conservative storage preflight. The current 29m39s 1080p plan estimates 12.36 GiB free required versus 12.31 GiB available on C: at verification. The backend and UI now expose this estimate before saving. The new guarded proxy, owned staging, bounded subprocess output, Windows worker Job Object, stage pruning and capacity display are active after an idle restart. The session (one section), five jobs and completed MP4 were preserved; HTTP Range returned 206. Backend suite: 102 passed; Ruff and frontend build passed. P0-2 source-time/discontinuity proof, P0-4 cancellation/reset race coverage, P0-6 durable staging ownership/capacity tests, and P0-7 hostile transport/all-path proof remain open.

Final transport increment: extractor subprocesses now clear inherited proxy bypass settings and force their descendants through the guarded local proxy. Decode-check logs are bounded. Metadata inspection and a five-second 360p Twitch export passed with these settings (583,762-byte MP4; 14.204 s total), using isolated temporary media that was then removed. P0-7 still needs adversarial redirect/HLS cases and proof for all subprocess network paths.

A private-fragment child-client regression confirms CONNECT 403 with no request reaching the local listener, even under inherited `NO_PROXY=*`. Full backend suite: 102 passed.

At final status check a new user export job 52af4ced-9cf8-4595-9203-f0384f6b43d9 was running in the retrieval stage. Do not restart the app or delete temporary media until it is terminal. The earlier completed MP4 and session remain available.


User-directed output change, 27 November 2026: Windows export root is now `<previous-output-folder>`; startup fails if unavailable rather than falling back to C:. The browser Download MP4 button still follows browser settings and creates an additional copy. Seven previously completed MP4s and their seven sidecars were copied and size-checked in D:, leaving the C: originals untouched. The current export job 52af4ced-9cf8-4595-9203-f0384f6b43d9 is still encoding under the older C: output root and must finish before session-preserving activation. Backend suite: 104 passed; Ruff and frontend build passed before the final wording adjustment.

Activation result: the encoding job finished successfully; its 692,326,013-byte MP4 and sidecar were copied to D:. The app was restarted idle on the local server process using the import-safe session restore helper. The restored session has two sections, six jobs and two successful exports, both with D: paths. Both job files returned HTTP 206 for a one-byte Range request. Output capacity reports about 558.31 GiB free on D: and 11.67 GiB on the C: work volume. Eight existing MP4s and eight sidecars are now on D:; C: originals were preserved. The temporary restart snapshot was removed.


29 November 2026 output-folder correction: At the user's request, new Windows MP4 exports now use the existing `D:\Downloads` folder. The previous `<previous-output-folder>` folder was absent at inspection, so no old files were moved. The destination passed the actual writable-directory probe. Focused storage tests (2), Ruff, and frontend build passed. The app was not running during this change; the new root takes effect on its next launch. Browser-triggered Download MP4 copies still follow browser settings.


## P0-4 worker startup and publication race, 29 November 2026

`backend/src/streamscout/jobs/supervisor.py: _start_next` now turns a worker spawn failure into a terminal `WORKER_START_FAILED` job, clears the active slot and keeps later submissions usable. `_monitor` retains a confirmed successful export result when a Cancel request races with result delivery, so a published MP4 does not lose its download link. Focused regressions cover both paths; the full backend suite passed 106 tests and Ruff passed. This is a P0-4 increment, not completion: cooperative cancellation and reset at every acquisition/encode/publication boundary, process and IPC handle cleanup, and real Windows process-tree failure cases remain to be proved. The local web app was not running during this change; no user output was touched.


## P0-4 spawned cancellation and reset preservation, 29 November 2026

A real Windows spawned-worker regression now sends a cancel event through `JobSupervisor.cancel` and verifies that the monitor reaches `cancelled`, clears the active slot, and leaves no live worker. An API reset regression simulates shutdown reporting `CLEANUP_PENDING`: the partial session file and published MP4 remain intact; a retry then removes only the owned temporary session directory. Full backend suite: 108 passed; Ruff passed. These tests cover the worker control path and reset guard, not FFmpeg/yt-dlp cancellation at every stage or IPC/process handle lifetime under repeated jobs. P0-4 remains open. The local app was not running and no user outputs were changed.


## P0-4 cooperative media cancellation, 29 November 2026

The worker cancel event now reaches metadata extraction, audio retrieval and decode, section retrieval, and FFmpeg encoding. Retrieval polls the event and interrupts retry backoff; encoding polls it within 250 ms and stops its child; export checks again before validation and before publication. Isolated child-process tests verify cancellation during active retrieval and encoding leaves each child stopped; a metadata extractor cancellation test passes. The full backend suite passed 111 tests and Ruff passed. The live app was left running with its user analysis job untouched; that job later succeeded. This advances P0-4 but does not close it: validation subprocesses still rely on forced worker termination, reset is still synchronous, and repeated-job IPC/process handle cleanup plus real end-to-end FFmpeg/yt-dlp reset races remain unproved. Do not mark P0-4 complete.


## P0-4 gate closure, 29 November 2026

P0-4 is closed against its planned worker-lifecycle checks. Cooperative cancellation reaches metadata, analysis decoding, yt-dlp retrieval, FFmpeg encoding, and pre-publication validation; forced termination remains the fallback. Isolated live-tool checks cancelled public Twitch yt-dlp retrieval after two seconds (`CANCELLED`, zero temporary files) and an actual FFmpeg encode after one second (`CANCELLED`). A cancelled frame-timestamp validator stops its child. A publication/cancel race retains the successful MP4 result. Spawn failure and an abrupt worker crash become terminal jobs. The parent drains a 2 MB result before worker exit, and a three-job regression verifies IPC queues and process handles close. A Windows Job Object test verifies a worker descendant dies on worker exit; taskkill failure falls back to worker kill. Reset now returns 202 promptly, exposes closing/reset-error state with retry, prevents overlapping cleanup, and waits for worker, monitor, and stop helper before removing owned temporary files. An API test with a real spawned writer verifies deletion occurs only after that worker exits and published MP4 remains. Full backend suite: 116 passed; Ruff and frontend build passed. The service was restarted idle with its session and five terminal jobs preserved; `/` returned 200. Remaining long-duration and hostile-source stress testing belongs to release verification, not a known P0-4 implementation gap. Continue with P0-2 source-time correctness, P0-6 storage crash cases, and P0-7 transport coverage before adopting the faster download strategy.

## P0-6 orphan staging recovery, 29 November 2026

`media.py: prune_abandoned_stages` now removes an old owned stage containing a prepared sidecar only when its manifest names a valid output filename and no published MP4 exists at that name. It preserves recent stages, unknown files, malformed sidecars, and stages referring to a published MP4. This closes one leak after a crash before the media rename without deleting completed output. A fault test also injects a disk-full error during sidecar writing and verifies that no MP4 or partial sidecar is published. The focused publication suite passed 9 tests; the full backend suite passed 118 tests; Ruff passed. The local web service was not running, so no session was interrupted and no user output was touched. P0-6 still needs a durable ownership/attempt manifest, concurrent capacity accounting, and broader crash/disk fault tests before closure.

## P0-6 acquisition cleanup and post-retrieval capacity, 29 November 2026

`media.py: get_section` now removes all attempt-prefixed temporary files if retrieval returns zero or multiple media files instead of leaving ambiguous scratch behind. `export_one` rechecks the output-volume allowance after acquisition has consumed its scratch space and before beginning CPU encoding; it removes the acquired file when this check fails. Focused storage/retrieval tests passed 38 tests; full backend suite passed 120 tests; Ruff passed. The local service was not running, and no user output was touched. This avoids a known scratch leak and wasted encoding when free space drops during retrieval; it does not reserve disk capacity against another process. P0-6 remains open for durable attempt ownership and broader crash/capacity fault tests.

## P0-6 durable attempt marker, 30 November 2026

New export staging directories now contain an fsynced JSON ownership marker with schema version, stage ID, worker attempt ID and creation time. The worker passes its job attempt ID to `export_one`, and startup recovery still accepts the legacy plain-name marker for old stages. Ownership checks reject corrupt, oversized or mismatched markers; a simulated marker fsync failure removes the empty attempt directory and returns `WRITE_FAILED`. Focused publication/supervisor tests: 21 passed; full backend suite: 122 passed; Ruff passed. The idle live service was restarted with this update; `/health` and `/` returned 200. P0-6 still needs capacity coordination against a second app instance or other writers and additional crash/disk fault coverage.

## P0-6 instance and publication failure gates, 30 November 2026

`storage/instance_lock.py: single_instance` now holds an output-root-specific cross-process lock for the lifetime of `serve`. The launcher acquires it before `create_app` can run startup recovery, preventing a second StreamScout process from inspecting or modifying the same staging area. On Windows it uses a named OS mutex, released automatically after an abrupt process exit; other platforms use a file lock. Tests prove second-process refusal and crash release. Publication tests now inject a media-rename write failure and an actual subprocess crash immediately after the media rename. In both cases existing output remains intact; after the crash, startup reconciliation recovers the new MP4's sidecar. Focused tests: 16 passed; full backend suite: 126 passed; Ruff passed. The app was idle and restarted; `/health` and `/` returned 200, and a second live launcher exited with `INSTANCE_RUNNING`. This improves storage coordination between StreamScout instances but does not reserve space against other programs writing to the disk. No download speed change was measured or claimed. The user reports source-range matching has been proven, so this increment did not revisit P0-2.
