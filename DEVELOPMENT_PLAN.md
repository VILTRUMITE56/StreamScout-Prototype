# StreamScout Development Plan

**Baseline:** [SRS v2.0](StreamScout_SRS.md) and [Implementation Design v1.0](StreamScout_Implementation_Design.md)  
**Status:** Planned; no milestone marked complete  
**Prepared:** 25 November 2026

Build StreamScout through small increments that produce observable behavior. Prove platform access and selected-range export early, before investing in the complete analysis interface. The SRS remains authoritative for algorithms, limits, error semantics, and release acceptance criteria.

## Working rules

- Complete the stated dependencies before starting dependent work. Independent pure-function work can proceed while a platform issue is investigated, but a failed platform gate blocks the corresponding support claim.
- Keep each milestone in a reviewable change; split its checklist into smaller commits where useful.
- Add tests with the behavior they verify. The final testing milestone integrates and hardens existing tests rather than introducing testing for the first time.
- Use deterministic offline media fixtures for correctness and controlled HTTP fixtures for transport failures. Public VODs are release smoke tests, not the sole automated test suite.
- Record commands, actual results, dependency versions and relevant artifacts in `docs/milestones/Mxx.md` as work completes. These reports are future deliverables, not existing evidence.
- Mark a milestone complete only when its exit checks pass and its demo is reproducible. A documented failure is useful evidence but is not a pass.
- Preserve local processing, CPU operation, both required platforms and all three output modes. Speech/laughter detection, embedded previews, GPU optimization and persistent projects remain deferred.

## Milestone overview

| Milestone | Deliverable | Depends on |
|---|---|---|
| M01 | Repository, development tools and offline test harness | None |
| M02 | Dependency diagnostics and source metadata adapters | M01 |
| M03 | Verified audio and late-range retrieval on both platforms | M02 |
| M04 | Secure local service and temporary session store | M01, M02 |
| M05 | Supervised jobs, cancellation and safe reset | M04 |
| M06 | Accurate single-range export and safe publication | M03, M05 |
| M07 | Browser workflow for inspection and manual export | M06 |
| M08 | Streaming audio decode and chunk coverage | M03, M05 |
| M09 | Deterministic activity detection and scoring | M08 |
| M10 | Progressive segment recommendations | M09 |
| M11 | Live updates and reconnect recovery | M05, M10 |
| M12 | Candidate review, settings and protected edits | M07, M11 |
| M13 | Bounded visual analysis | M10, M11 |
| M14 | Multiple ranges, combined outputs and provenance | M06, M12 |
| M15 | Failure recovery and security hardening | M12, M13, M14 |
| M16 | Benchmarks, usability and release verification | M15 |

M03 is the platform feasibility gate. M07 is the first complete user-visible vertical slice. M12 delivers useful audio-based discovery. M16 is the MVP release gate. This order deliberately tests downloading before advanced recommendations because efficient source retrieval is the largest feasibility dependency.

## M01 Project initialization

**Outcome:** A developer can build the UI and run backend tests from a clean checkout.

- [ ] Create the frontend/backend/module directories defined in the implementation design.
- [ ] Configure React, TypeScript, Vite, Python packaging, linting and test runners.
- [ ] Add dependency manifests and a documented lockfile generation procedure; finalize media-related pins after M03.
- [ ] Add `.gitignore` rules for virtual environments, node modules, media, outputs, caches, tokens and local configuration.
- [ ] Add synthetic timestamped A/V, silence and transient-fixture generation utilities.
- [ ] Add Windows setup instructions and an automated offline check command.

**Exit checks:** Frontend production build and type checks pass; backend imports and a meaningful timestamp-validation fixture test pass. Generated artifacts do not appear as source changes. No network source is needed for offline checks.

**Demo:** Run the documented build/check commands on Windows.  
**Acceptance coverage:** NFR-06 and NFR-07 foundations; subsequent milestones supply product tests.

## M02 URL validation and metadata retrieval

**Outcome:** A diagnostic command inspects one supported recording or explains why it cannot.

- [ ] Implement typed source metadata, format choices and capability states.
- [ ] Implement exact URL normalization and allowlisted YouTube/Twitch adapters.
- [ ] Isolate yt-dlp invocation; disable ambient configuration/plugins and redact sensitive output.
- [ ] Implement dependency checks for Python packages, FFmpeg/ffprobe, encoders, Deno and matching EJS components.
- [ ] Distinguish missing title/thumbnail from required duration/video information and absent audio.
- [ ] Implement bounded inspection deadlines and typed extraction failures.

**Exit checks:** Accepted URL variants resolve to the expected single video ID. Live, playlist-only, deceptive-host, invalid-duration and over-limit inputs fail correctly. Optional metadata uses fallbacks. Missing executables produce actionable diagnostics. Public sources from both platforms return metadata or a clearly recorded compatibility blocker.

**Demo:** Inspect a public source on each platform and an invalid URL.  
**Acceptance coverage:** AT-01; inspection portions of AT-02, AT-08, AT-16 and AT-17.

## M03 Media retrieval feasibility

**Outcome:** The media pipeline proves it can analyze audio and fetch late source ranges efficiently.

- [ ] Implement validated transport destinations, redirect/manifest checks and bounded acquisition.
- [ ] Probe audio-only availability and the disclosed low-resolution combined A/V fallback.
- [ ] Retrieve a 60-second range well away from the start on each platform.
- [ ] Verify source-offset mapping, including separate tracks and segmented delivery across the fixture set.
- [ ] Normalize each probe to a playable MP4 and measure transfer behavior independently of output size.
- [ ] Record tested versions and protocols; generate final initial dependency locks.
- [ ] Disable strategies that cannot enforce transport restrictions or efficient seeking.

**Exit checks:** Both platforms pass audio access, late-range retrieval and playback verification. No implicit full-source video fallback occurs. Recorded network/payload counts distinguish measurements from estimates. Unsupported sources produce capability failures rather than false success.

**Demo:** Replay the capability report's commands and inspect its downloaded range timestamps.  
**Acceptance coverage:** AT-02; transport portions of AT-09, AT-10 and AT-17.

**Stop condition:** If either platform cannot meet the access/range contract, document the failing dependency and resolve it or explicitly revise scope. Do not conceal the failure behind successful metadata retrieval.

## M04 Local API and session state

**Outcome:** A protected localhost API owns one temporary session and serves the built UI shell.

- [ ] Implement startup configuration, single-instance lock, loopback binding and health/diagnostic routes.
- [ ] Implement per-launch token, exact Host/Origin checks, request limits and same-origin serving.
- [ ] Create strict Pydantic schemas, in-memory state store, revision counter and exception mapping.
- [ ] Add session snapshot and section CRUD service logic; reject arbitrary filesystem/command fields.
- [ ] Implement idempotency storage and documented capacity/conflict behavior.
- [ ] Generate frontend types from OpenAPI.

**Exit checks:** Unauthorized and hostile-origin requests fail. A second session conflicts. Invalid times, stale revisions and unknown fields are rejected. Repeated keys cannot create duplicate state. Snapshot and revision updates are atomic.

**Demo:** Authenticated API tests create and edit a manual section; unauthenticated requests fail.  
**Acceptance coverage:** API portions of AT-07, AT-17 and AT-20.

## M05 Jobs, cancellation and cleanup

**Outcome:** Long work runs outside the API and can be stopped safely.

- [ ] Implement a spawned worker, bounded queues, typed messages and single-writer API reduction.
- [ ] Add job status, cancellation and retry-attempt identifiers; reject stale worker events.
- [ ] Implement Windows process-tree ownership and graceful/forced termination.
- [ ] Integrate inspection as an asynchronous job; expose queued/running/terminal states.
- [ ] Implement root containment, ownership manifests, cancellation-before-cleanup and reset admission locking.
- [ ] Keep published output roots outside cleanup even before production export is enabled.

**Exit checks:** API requests remain responsive during a controlled long task. Queue limits work. Cancel interrupts queued/running/backoff work within SRS timing limits. No descendant processes remain after shutdown. Reset never deletes sentinel files in the output root or through a junction escape.

**Demo:** Start, cancel and reset a controlled job while polling its state.  
**Acceptance coverage:** AT-13; process/cleanup portions of AT-12, AT-15, AT-17 and AT-20.

## M06 Single-range download and export

**Outcome:** One manually selected interval becomes a validated persistent MP4.

- [ ] Implement immutable export planning for one range, resolved quality and capacity estimation.
- [ ] Revalidate source identity/format when execution begins and refresh expired transport URLs safely.
- [ ] Implement range acquisition, timestamp mapping, accurate trimming and SRS codec normalization.
- [ ] Validate actual codec properties, decoded boundaries, duration and synchronization.
- [ ] Add collision-safe names, staging, atomic media publication and JSON provenance.
- [ ] Add completed-output access by opaque ID with HTTP range support.

**Exit checks:** Timestamped fixtures meet SRS cut/duration/sync tolerances, including non-zero starts and separate A/V. Unavailable quality never silently downgrades. Disk/write failures never publish partial media. Completed files survive reset and restart. Test crashes before and between media/sidecar publication.

**Demo:** Export a late manual interval from each platform through the API and play the result.  
**Acceptance coverage:** AT-09, AT-10, AT-12; single-range portions of AT-11 and AT-16.

## M07 Initial frontend integration

**Outcome:** A user can inspect a source and download a manually entered section from the browser.

- [ ] Implement URL/metadata panel, capability messages and dependency-error display.
- [ ] Add manual timestamp entry, actual quality selector and export-plan confirmation.
- [ ] Add job polling, cancellation, output location and completed-file access.
- [ ] Implement authenticated API client, error presentation and duplicate-click protection.
- [ ] Show external timestamped source links and reset confirmation.

**Exit checks:** A browser test completes inspect → manual range → accepted plan → output. Invalid ranges and unavailable operations remain understandable. No-audio media can be manually exported when capable. Controls work by keyboard at 1280×720.

**Demo:** Complete the first end-to-end browser workflow on both platforms.  
**Acceptance coverage:** AT-08; initial workflow portions of AT-07 and AT-18.

## M08 Audio decoding and coverage engine

**Outcome:** Long audio is processed in bounded chronological chunks.

- [ ] Stream selected compressed audio into mono 16 kHz decoding.
- [ ] Implement 120-second core chunks, bounded buffers and 30-second retained feature context.
- [ ] Track sample/source-time mapping and exact ownership at chunk boundaries.
- [ ] Record attempted versus successful coverage and explicit failed intervals.
- [ ] Add cancellable timeouts, rolling scratch eviction and seek-aware continuation after failure.

**Exit checks:** Chunked fixture decoding matches the complete decoded timeline without duplicate/missing samples at boundaries. Silence, no audio and corrupt intervals remain distinct. Memory does not grow with decoded source duration. A failed interval is never counted as analyzed silence.

**Demo:** Process a long synthetic fixture while observing coverage and bounded memory.  
**Acceptance coverage:** Coverage foundations for AT-03, AT-08, AT-15 and AT-16.

## M09 Activity detection and scoring

**Outcome:** Audio chunks produce deterministic measurements and activity events.

- [ ] Implement the exact SRS frame/hop sizes, aggregation, baseline and score formula.
- [ ] Add silence gating, thresholding, run retention and round-half-up behavior.
- [ ] Implement Balanced/Fast/Thorough settings validation and immutable run snapshots.
- [ ] Store versioned compact feature arrays and evidence; exclude semantic labels.
- [ ] Add score and active-density summaries for arbitrary measured ranges.

**Exit checks:** Silence and controlled transients produce expected scores. Chunked and whole-fixture processing agree. Sensitivity changes predictable detections. Missing coverage produces partial/null summaries rather than fabricated scores.

**Demo:** Print timestamped measurements and activity events for known audio fixtures.  
**Acceptance coverage:** AT-03 and AT-04.

## M10 Segment recommendations

**Outcome:** Activity events become useful, progressively stable candidate sections.

- [ ] Implement gap merging, context padding, source-boundary clipping and gap barriers.
- [ ] Add deterministic splitting at the SRS maximum automatic duration.
- [ ] Implement provisional frontiers, stable candidate IDs and supersession events.
- [ ] Preserve user snapshots and dismissal tombstones during regrouping.
- [ ] Enforce visible-candidate limits with omitted counts and deterministic ranking.

**Exit checks:** Early activity produces candidates before source completion. Adjacent chunks do not duplicate events. Recommendations never cross failed coverage or pad solely to reach ten minutes. Frozen split prefixes remain unchanged. All automatic ranges respect the 30-minute cap.

**Demo:** Feed a fixture with events around chunk boundaries and inspect successive candidate revisions.  
**Acceptance coverage:** AT-05; grouping/limit portions of AT-07 and AT-20.

## M11 Progressive events and reconnect

**Outcome:** The UI can follow running analysis and recover without losing state.

- [ ] Implement revisioned SSE events, replay buffer and heartbeat.
- [ ] Add atomic snapshot cursor capture and subscription replay.
- [ ] Implement authenticated fetch-based SSE client with deduplication and polling fallback.
- [ ] Restore active jobs after browser refresh; invalidate old references on backend restart.
- [ ] Keep full feature arrays off the event channel and coalesce ordinary progress updates.

**Exit checks:** Reconnect inside/outside replay retention, duplicate events and snapshot races converge to the exact server snapshot. Browser closure does not cancel work. Terminal/results events survive queue pressure. Tokens never appear in event URLs.

**Demo:** Reload and disconnect the browser during analysis, then recover its live state.  
**Acceptance coverage:** AT-14; event-bound portions of AT-20.

## M12 Recommendation review and analysis controls

**Outcome:** The browser supports the complete audio-based discovery workflow.

- [ ] Add preset/custom settings, degraded-retrieval confirmation and run replacement behavior.
- [ ] Show coverage, activity score/density, measured evidence, timestamps and provisional status.
- [ ] Implement selection, manual addition, editing, removal and conflict presentation.
- [ ] Keep unsaved drafts separate from authoritative server state.
- [ ] Lock selected ranges and queued plans against later candidate changes.
- [ ] Make zero-candidate and partial-analysis results useful through manual export.

**Exit checks:** Users can analyze, review, edit and export without expert tuning. Continuing analysis cannot move a locked selection or restore a dismissed recommendation. Boundary edits recompute summaries correctly; keyboard navigation and errors remain usable.

**Demo:** Complete default audio analysis → adjusted recommendation → separate export.  
**Acceptance coverage:** AT-04, AT-07, AT-08; analysis UI portions of AT-18.

## M13 Visual analysis

**Outcome:** Audio candidates gain bounded, optional visual evidence.

- [ ] Select and coalesce event windows using the SRS presets and budgets.
- [ ] Retrieve only verified low-resolution windows and sample/resize frames.
- [ ] Compute normalized grayscale difference and attach measured evidence.
- [ ] Track per-candidate unavailability and run-level budget exhaustion.
- [ ] Release raw frames promptly and preserve audio-first publication.

**Exit checks:** Changed/identical frame fixtures behave as specified. Fewer than two frames, transport failure, timeout and budget exhaustion degrade gracefully. No whole-source visual retrieval occurs; visual arrival never changes final audio score or boundaries.

**Demo:** Show visual evidence on one candidate and a clear unavailable reason on another.  
**Acceptance coverage:** AT-06; visual resource portions of AT-16.

## M14 Multiple-range and combined export

**Outcome:** Separate, combined and both modes produce consistent outputs from accepted plans.

- [ ] Extend planning to up to 100 section snapshots and reject duplicates/stale revisions.
- [ ] Preserve selected overlaps in separate outputs and union them for combined output.
- [ ] Reuse acquisition artifacts and compatible normalized segments within a job.
- [ ] Normalize common stream properties and validate concatenation joins.
- [ ] Generate complete source-to-output provenance mappings.
- [ ] Preserve successful separate files when later ranges fail; withhold incomplete combined output.

**Exit checks:** Overlap/adjacency fixtures yield exact planned order and durations. Both mode follows its disclosed two different range definitions. Cut/sync tolerances hold at joins. Retrying failed units does not recreate completed outputs; expired plans and excessive selections fail clearly.

**Demo:** Export overlapping sections in all three modes and compare playback with sidecars.  
**Acceptance coverage:** AT-11; multi-output portions of AT-09, AT-10, AT-12, AT-15 and AT-20.

## M15 Recovery and security hardening

**Outcome:** Cross-component failures preserve user work and respect local-service boundaries.

- [ ] Inject rate limits, media expiration/change, corrupt chunks, stalled encoders and worker crashes.
- [ ] Verify total retry budgets, cancellation during waits and accurate partial-success states.
- [ ] Exercise reset during encoding, publication and queued work.
- [ ] Test hostile Host/Origin, redirects, private destinations, traversal and reparse-point escapes.
- [ ] Verify diagnostics redact credentials and signed URLs before persistence.
- [ ] Exercise unknown disk estimates, low disk, unwritable roots and orphan recovery.

**Exit checks:** Failure matrix yields the specified error/action without unbounded retry, orphan processes, misleading completion or completed-output loss. Security fixtures cannot reach arbitrary files/commands or disallowed destinations. No default telemetry/AI calls occur.

**Demo:** Run the automated fault-injection and Windows lifecycle suite with retained evidence.  
**Acceptance coverage:** Complete AT-12, AT-13, AT-15, AT-17 and AT-20; failure portions of AT-16.

## M16 Testing, optimization and release

**Outcome:** The MVP has measured operating limits and reproducible installation.

- [ ] Run the complete offline test suite and browser workflow tests on Windows 11.
- [ ] Run approximately one-hour and eight-hour benchmarks on each platform; record missing sources as unmet gates.
- [ ] Measure inspection/first-result/audio/visual/export times separately, with transfer methodology, memory, scratch use, coverage and selected duration.
- [ ] Verify Balanced analysis stays below 3 GiB aggregate backend memory and 2 GiB scratch, plus SRS responsiveness/cancellation targets.
- [ ] Evaluate conversation, loud gameplay/music and quiet-content examples; document detector misses and avoid unsupported relevance accuracy claims.
- [ ] Optimize measured bottlenecks without weakening coverage, security, precision or deterministic behavior; rerun affected checks after changes.
- [ ] Verify keyboard-only operation at 1280×720 and complete a clean-machine setup using locked dependencies.
- [ ] Finish launcher, README, dependency update/retest instructions and release capability report.

**Exit checks:** Every mandatory SRS acceptance row has passing evidence. Remaining content/platform limitations are stated precisely. The eight-hour/ten-minute aspiration is reported honestly and is not a mandatory pass threshold. No deferred feature is required to ship.

**Demo:** Fresh installation → public source analysis → adjusted selections → both export modes → reset with outputs preserved.  
**Acceptance coverage:** AT-16, AT-18, AT-19 and final regression of AT-01 through AT-20.

## Acceptance traceability

| SRS test | Primary milestone owners |
|---|---|
| AT-01 | M02 |
| AT-02 | M03 |
| AT-03 | M08, M09 |
| AT-04 | M09, M12 |
| AT-05 | M10 |
| AT-06 | M13 |
| AT-07 | M04, M10, M12 |
| AT-08 | M02, M07, M08, M12 |
| AT-09 | M03, M06, M14 |
| AT-10 | M06, M14 |
| AT-11 | M14 |
| AT-12 | M05, M06, M14, M15 |
| AT-13 | M05, M15 |
| AT-14 | M11 |
| AT-15 | M08, M14, M15 |
| AT-16 | M02, M06, M08, M13, M15, M16 |
| AT-17 | M02, M03, M04, M05, M15 |
| AT-18 | M07, M12, M16 |
| AT-19 | M16 |
| AT-20 | M04, M05, M10, M11, M14, M15 |

## Completion record template

For each milestone, record its implementation commit, changed modules, exact test/demo commands, pass/fail results, artifacts, measured values where relevant, and unresolved blockers. Include approved deviations from the SRS/design and corresponding document updates. Do not mark later milestones complete solely because their UI or API placeholder exists.

Set delivery estimates after M03 establishes actual platform/tool behavior. Keep scope and exit checks fixed while estimating; identify a smaller implementation increment if a milestone cannot remain reviewable.
