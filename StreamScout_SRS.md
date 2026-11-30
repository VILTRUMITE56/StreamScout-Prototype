# StreamScout — Software Requirements Specification

**Version:** 2.0  
**Status:** Finalized implementation baseline; implementation and platform validation pending  
**Date:** 25 November 2026 (Asia/Manila)  
**Audience:** Product owner, developers, AI coding agents, and testers  
**Target:** Single-user, local-first application on Windows 11

This document supersedes [version 1.0](docs/archive/StreamScout_SRS_v1.md). The [review and requirement disposition](StreamScout_SRS_Review.md) explains gaps, contradictions, feasibility findings, and scope changes. “Finalized” describes the specification, not a claim that software or benchmarks have passed. No working application was available during this review.

## 1. Purpose and requirements conventions

StreamScout finds activity-rich portions of long YouTube and Twitch recordings, then exports selected source sections for the user's existing AI clipping software. It is a source-footage pre-filter. It does not create final short clips or interpret the meaning of a stream.

**MUST/SHALL** denotes an MVP release requirement. **SHOULD** denotes a preferred behavior whose omission must be documented. **MAY** denotes an optional implementation choice. Features explicitly marked **Deferred** are outside the MVP and cannot block it. Numbered functional and non-functional requirements are normative; algorithms, limits, lifecycle rules, and contracts referenced by them are also normative unless labeled a target or example.

Defaults in this revision are engineering decisions made to close v1 ambiguities. They are not experimentally calibrated values or newly discovered user preferences. Changing a default requires updating this document, its settings version, and affected acceptance tests. Changing a product constraint or dropping a MUST requires an explicit scope revision; a silent fallback is not acceptable.

### 1.1 Definitions

| Term | Definition |
|---|---|
| Supported source | One completed public recording with a finite duration, accessible without user authentication or DRM and meeting the capability checks in section 3. |
| Analysis coverage | Source intervals successfully analyzed, distinct from intervals merely attempted or downloaded. |
| Activity bin | A one-second source interval containing aggregated audio measurements. |
| Candidate | An automatically proposed range with measured evidence; it can be provisional or final. |
| User section | An editable range derived from a candidate or manually created by the user. |
| Activity score | A reproducible 0–100 audio heuristic, not a probability, semantic classification, or entertainment rating. |
| Export | Retrieval and processing of selected ranges into persistent MP4 files. The UI may call this “Download sections.” |
| Temporary session | State retained through browser refresh while the backend runs, but not a permanent project or restart-resumable workspace. |
| Partial retrieval | Requesting selected time intervals, allowing necessary manifests, indexes, keyframes, and adjacent fragments; it does not promise exact-byte retrieval. |

All internal source positions and API timestamps use integer milliseconds and half-open intervals `[start_ms, end_ms)`. Display as `HH:MM:SS` or `HH:MM:SS.mmm`, including hours above 23. UTC timestamps describe job creation; source offsets never use wall-clock time zones.

## 2. Product goals, boundaries, and success

### 2.1 Required outcome

A user can inspect a supported recording, run progressive audio analysis, see evidence-backed candidates, inspect available visual evidence, edit or add ranges, select available quality, and save separate MP4s, a combined MP4, or both. Completed files survive cancellation, session reset, and backend restart.

The normal analysis path reads the entire audio timeline, preferably from an audio-only rendition. This can download the complete compressed audio track. It must not require the complete high-quality video. Sparse visual checks enrich audio candidates; they do not provide complete visual-event coverage.

Longer sections, often 10–30 minutes when activity supports them, remain the product intent. There is no minimum automatic duration and no artificial padding to reach ten minutes. A quiet source may legitimately produce no candidates; manual ranges keep export useful in that case.

### 2.2 MVP and deferred scope

| MVP release scope | Deferred beyond MVP |
|---|---|
| Windows 11, CPU baseline, React/TypeScript UI, Python/FastAPI backend | Other operating systems, installer, GPU-specific acceleration |
| Public completed YouTube videos/archived streams and Twitch VODs | Live capture, playlists, channels, Twitch clips, local uploads, other platforms |
| Continuous audio analysis using energy, relative rises, and transient measurements | Speech-presence/VAD, pitch tracking, laughter/excitement proxies, semantic detectors |
| Bounded visual comparison near audio activity, with graceful degradation | Whole-source visual discovery, dense scene detection |
| Progressive recommendations, boundary editing, selection, removal, manual ranges | Merge/split UI and custom ordering |
| Timestamped external source link | Embedded platform player and locally generated preview media |
| Available source qualities and accurate H.264/AAC MP4 export | Stream-copy “fast cuts,” HDR export, export presets for unnamed clipping products |
| Separate/combined/both modes in source-time order | Captions, vertical crop, titles, transitions, final-clip editing |
| Cancel, bounded retry, browser reconnect, safe cleanup | Pause/resume across backend restarts, persistent project history, multiple sessions |

No local AI models, speech recognition, LLMs, paid inference, cloud AI, hosted backend, telemetry by default, accounts, or collaboration are permitted. No cookies imported from browsers, credential entry, DRM circumvention, proxy rotation, or access-control workarounds are part of the MVP. Standard anonymous platform retrieval through tested dependencies is allowed; sources needing additional credentials or unsupported access mechanisms must fail clearly.

### 2.3 Success and performance interpretation

Passing the acceptance matrix in section 13 is the release criterion. Runtime behavior must be demonstrated on both platforms; extractor support alone is insufficient.

Analyzing eight hours in approximately ten minutes remains an **optimization target**, equivalent to 48 times source duration throughput. It is not a release service-level guarantee. For scale, eight hours of compressed audio at 64 kbit/s is about 230 MB, or about 461 MB at 128 kbit/s, excluding protocol overhead. These arithmetic examples are not measurements or promises about available renditions. Export re-encoding is a separate workload and is excluded from the analysis target.

## 3. Source and feasibility contract

### 3.1 Accepted inputs

Accept HTTPS YouTube URLs for one video (`youtube.com/watch?v=…`, `youtu.be/…`, and `/live/…` when it resolves to a completed archive) and Twitch `twitch.tv/videos/<numeric-id>` URLs. Accept documented `www`/mobile host variants through exact host matching. Normalize to one platform ID and canonical URL. Ignore recognized tracking/start-time parameters after identifying the source; analysis covers the complete recording. A YouTube watch URL with a playlist parameter still means that single video; a playlist-only URL is rejected.

Reject unsupported paths, deceptive host suffixes, URL user information, explicit ports, IP-literal hosts, file URLs, channel pages, upcoming/current live streams, missing or non-finite duration, recordings longer than 24 hours, and sources without usable video. Unknown duration blocks analysis and export; absent title or thumbnail does not. Metadata must distinguish the absence of an audio track from an existing but silent/muted audio track.

Sources without audio may still be inspected and manually exported if video range retrieval works. Analysis is unavailable with a specific explanation; video-only discovery is deferred. Silent or muted audio counts as measured silence where decoding succeeds, and the UI warns about known muted intervals when metadata exposes them. Missing/corrupt intervals are coverage gaps, not silence.

### 3.2 Capability checks and fallback rules

Every session exposes `audio_analysis`, `visual_evidence`, and `range_export` as `unknown`, `available`, `unavailable`, or `degraded`, each with a reason. Metadata discovery gives preliminary capabilities; bounded media probes confirm them. Probes must include a seek away from the beginning for each retrieval strategy before it is used for arbitrary ranges.

| Operation | Preferred path | Allowed degradation | Disallowed fallback |
|---|---|---|---|
| Audio analysis | Lowest suitable audio-only rendition, with preference for at least 48 kbit/s when bitrate is known | Lowest-bitrate combined A/V rendition at or below 480p, with disclosed transfer estimate and user confirmation before starting | Silently downloading a full higher-resolution source or switching rendition after analysis starts |
| Visual evidence | Bounded low-resolution windows around audio events | Skip with reason when unavailable, too slow, or budget exhausted | Fetching whole-source video to obtain a few frames |
| Export | Tested seek/range strategy at selected resolution | Necessary neighboring fragments/keyframes, then local normalization | Downloading from the start or the whole source merely because seeking fails |

A source with an unusable range strategy remains inspectable and may be analyzable, but export is disabled. An unverified format cannot be advertised as range-export ready. Unexpectedly excessive range transfers must be stopped and reported. The special case where the user intentionally selects the entire source is allowed; that is an explicit full-source export.

yt-dlp exposes time-range downloads that require FFmpeg; this is evidence that range retrieval is implementable, not that every format seeks efficiently. The adapters must verify actual behavior. [yt-dlp documentation](https://github.com/yt-dlp/yt-dlp#usage-and-options)

Current YouTube retrieval also requires attention to supported JavaScript runtimes and yt-dlp's EJS components. Installation diagnostics must check the tested runtime and solver setup. [yt-dlp EJS guide](https://github.com/yt-dlp/yt-dlp/wiki/EJS)

Some YouTube clients/formats need Proof of Origin tokens and may fail with HTTP 403 without them. MVP support is conditional on anonymous retrieval working with the approved dependency set; automatic third-party token-provider installation is out of scope. If this prevents a credible YouTube release test, the platform feasibility gate fails and the support claim must be reconsidered explicitly. [yt-dlp PO Token guide](https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide)

### 3.3 Evidence required before feature expansion

Phase 0 must test one public source on each platform on Windows: inspect metadata, obtain analysis audio, retrieve a 60-second range at a late timestamp, decode it, and create a normalized MP4. Record tool versions, source format/protocol, wall time, transfer observations, source-offset correctness, and required setup. Include separate video/audio and segmented delivery cases across the test set.

Do not infer bandwidth savings from output file size. Distinguish received network bytes, downloaded payload bytes, and estimates. If tools cannot expose reliable network counts, use a documented measurement method during the feasibility benchmark and show `unknown` rather than an invented live counter.

## 4. Functional requirements

The original FR identifiers are retained for traceability. FR-06, FR-07, and FR-12 have explicit dispositions rather than implied MVP obligations.

| ID | Priority | Requirement |
|---|---|---|
| FR-01 | MUST | Validate and normalize one supported source URL under section 3 before invoking tools; reject invalid inputs with an actionable reason. |
| FR-02 | MUST | Inspect asynchronously; return source ID/platform, finite duration, display title or ID fallback, optional thumbnail, format choices, audio presence, and capability results. Missing mandatory media information blocks only the affected operation. |
| FR-03 | MUST | Provide a working Balanced default and Fast/Thorough presets with custom sensitivity, visual on/off and sample interval, grouping gap, and context controls within section 6 bounds. Freeze a settings snapshot for each run. |
| FR-04 | MUST | Process bounded audio chunks, expose stage/coverage/gaps and job state, and publish candidates from completed chunks before whole-source completion when qualifying activity exists. |
| FR-05 | MUST | Measure energy, relative level rise, and transient peak change using the deterministic, model-free baseline in section 6. Do not equate loudness with semantic interest. |
| FR-06 | Deferred | Speech-presence estimation is excluded from the MVP. A future detector requires a documented algorithm and an explicit decision about whether learned/statistical VAD violates the no-model constraint. |
| FR-07 | Deferred | Laughter/excitement proxy detection is excluded from the MVP. Do not show disabled or misleading detector labels suggesting it is implemented. |
| FR-08 | MUST | Attempt bounded visual comparison near qualifying audio events when enabled and available; show measured visual change or a reason for missing evidence. Visual failure must not invalidate audio candidates. |
| FR-09 | MUST | Group contiguous/nearby activity under section 6; preserve context, handle chunk boundaries and coverage gaps, cap automatic length at 30 minutes, and never pad to a minimum target. |
| FR-10 | MUST | Show range, duration, audio activity score, evidence availability, strongest activity timestamps, analyzed coverage, provisional/final status, and an external source link. Clearly label manual sections and scores retained from original evidence. |
| FR-11 | MUST | Edit boundaries, select/deselect, and remove user sections. Validate `0 <= start_ms < end_ms <= duration_ms`, a minimum manual/export duration of one second, and revision conflicts. Editing during analysis must be protected from later automatic changes. |
| FR-12 | MUST (link only) | Provide a timestamped external source link as the MVP preview affordance. Embedded or downloaded previews are deferred. Link opening is user initiated and does not guarantee playback stops at the section end. |
| FR-13 | MUST | Present only source-discovered, supported SDR resolution choices plus Best available, resolving the actual rendition and codec conversion before export under section 7. Never silently lower selected quality. |
| FR-14 | MUST | Retrieve only planned selected ranges plus required retrieval overhead; refuse unsupported seeking. Show range retrieval and encoding as distinct progress stages. |
| FR-15 | MUST | Export separate files, one combined file, or both, using source-time ordering and the overlap rules in section 7. Reuse retrieved/normalized media within a job. |
| FR-16 | MUST | Persist only validated completed outputs in the configured output directory; show their locations and provide file access by opaque ID. Never overwrite an existing user file. |
| FR-17 | MUST | Keep one temporary session, preserve it through browser refresh, and clear it only through defined reset/shutdown behavior. Warn before discarding active jobs or user selections/edits. Completed outputs are outside cleanup scope. |
| FR-18 | MUST | Provide typed actionable errors, bounded retry, partial-success states, and gap reporting. Failures must not corrupt completed recommendations or files. |
| FR-19 | MUST | Run the UI, backend, media processing, and analysis locally; contact source platforms only for source access. No AI uploads or default telemetry. |
| FR-20 | MUST | Cancel inspection, analysis, or export; stop owned child processes and prevent new work. Preserve completed results; identify cancelled/incomplete work. |
| FR-21 | MUST | Reconnect to a running session after browser reload or event interruption using authoritative snapshots and event revisions. Backend restart begins a fresh session without automatic job resumption. |
| FR-22 | MUST | Allow manual ranges, including when no candidates exist, analysis has gaps, or audio is absent. Export requires verified range capability rather than analysis completion. |
| FR-23 | MUST | Run dependency, filesystem, and capacity checks; disclose degraded retrieval before starting it; enforce bounded resource use and export free-space checks. |
| FR-24 | MUST | Freeze and display an export plan containing ranges, ordering, overlap treatment, actual quality, output mode, encoding behavior, and estimated size or an explicit unknown estimate. Export must use that exact accepted plan. |
| FR-25 | MUST | Keep a JSON sidecar with each successful output identifying original source ID/URL, source-to-output offsets, requested/actual quality, settings version where relevant, tool versions, and actual output properties. Exclude credentials and signed media URLs. |

## 5. Workflow and interface behavior

1. Start the local launcher. It checks dependencies/output access, starts the backend, and opens the UI. Runtime operation serves the built frontend from the same origin as the API; Vite is used during development/build.
2. Paste a URL and inspect it. Show progress, metadata, actual capabilities, and any blockers. Do not auto-start analysis.
3. Choose a preset or leave Balanced. Show when analysis requires a combined A/V rendition and obtain confirmation of that disclosed plan. Audio-only analysis needs no extra confirmation.
4. Analyze. Show successful coverage, skipped intervals, elapsed time, current stage, and provisional recommendations. A lack of recommendations is not an error. Cancel is always available for active work.
5. Review measured evidence and open the source link if desired. Edit, add, remove, and select ranges. Scores are explicitly labeled “Audio activity,” with visual evidence separate.
6. Request an export plan. Resolve overlaps and actual output quality; show total selected duration, estimated storage, and that precise cuts use encoding. Export may be queued while analysis runs; one resource-heavy job executes at a time.
7. Accept the plan and export. Show retrieval/encoding/validation stages. Completed separate files remain available even if a later range or combined output fails.
8. Start a new session or close the app. A confirmation explains which unfinished work and selections will be discarded. Closing only a browser tab leaves the backend and jobs running. The launcher provides explicit shutdown.

The desktop UI must work at 1280×720 and larger, remain keyboard operable, label inputs, show focus, and communicate errors/status without relying on color alone. Keep advanced signal parameters out of the main flow. Use indeterminate progress when no reliable denominator exists; do not display an ETA until a useful moving throughput estimate is available.

## 6. Analysis, scoring, and grouping specification

### 6.1 Presets and bounded processing

| Setting | Fast | Balanced (default) | Thorough | Custom bounds |
|---|---:|---:|---:|---|
| Audio coverage | Full timeline | Full timeline | Full timeline | Cannot disable audio for automatic discovery |
| Core chunk length | 120 s | 120 s | 120 s | Internal constant in MVP |
| Sensitivity threshold | 60 | 50 | 40 | Integer 20–80; lower means more sensitive |
| Visual evidence | Off | On | On | On/off |
| Frame sample interval in selected windows | — | 2 s | 1 s | 1–10 s |
| Maximum event windows per audio chunk | 0 | 2 | 4 | 1–4 when visual enabled |
| Grouping merge gap | 120 s | 120 s | 120 s | 0–300 s |
| Context before/after activity | 30 s / 60 s | 30 s / 60 s | 30 s / 60 s | Each 0–120 s |
| Maximum automatic candidate duration | 1,800 s | 1,800 s | 1,800 s | Fixed for MVP; manual edits may exceed it |

These presets vary candidate sensitivity and optional visual effort. They do not claim that sparse audio sampling achieves full coverage. Changing settings requires a new analysis run. Starting a replacement run warns before replacing automatic results; existing user edits may be retained as manual sections without a current-run score.

Use a sequential compressed audio stream with bounded decode buffers when supported; do not launch one independent network fetch per tiny audio frame. A source adapter may use chunk-range retrieval only after measuring its seek overhead. Decode to mono 16 kHz PCM in bounded batches. Keep the previous 30 seconds of feature context across chunks, not the entire decoded recording. Each one-second core bin is owned by exactly one chunk; overlap is context only and cannot duplicate evidence.

### 6.2 Deterministic baseline detector

1. Divide PCM into 20 ms frames with a 10 ms hop. Compute RMS and absolute peak on floating-point samples scaled to `[-1, 1]`, clamping logarithms with epsilon `1e-9`. Aggregate one-second bins using median frame RMS in dBFS and maximum peak in dBFS. Record counts for partial bins.
2. For each bin, obtain the trailing 30-second median RMS baseline `B` from successfully decoded preceding bins and its median absolute deviation `MAD`. Use at least `3 dB` as the scale: `S = max(1.4826 * MAD, 3)`. Until five preceding bins exist, use `B = -45 dBFS` and `S = 6 dB`. Reset history after a coverage gap.
3. Define `R = clamp((rms_db - B) / (4*S), 0, 1)`, `T = clamp((peak_db - B - 6) / 24, 0, 1)`, and `A = clamp((rms_db + 45) / 30, 0, 1)`. Set `score = floor(100 * (0.60*R + 0.25*T + 0.15*A) + 0.5)`; force zero when RMS is below `-60 dBFS`. This specifies round-half-up for these nonnegative scores. These are baseline heuristics to calibrate, not validated acoustic labels.
4. Mark a bin active at or above the selected threshold. Join active runs separated by at most two successfully analyzed seconds. Retain a run if it contains at least two active bins or one bin scoring at least 85. Record raw measurements and reason codes such as `relative_energy_rise` and `transient_peak`.
5. Store one-second features, not raw full-VOD PCM. Candidate audio score is the nearest-rank 90th percentile of its active-bin scores, excluding context-only bins and gaps. Show activity density (active-bin duration divided by measured duration) and measured coverage beside it, so one strong event does not imply sustained activity. A fully measured manual section with no active bins scores zero; a section with no measured bins has a null score. Incomplete coverage requires a partial score label. Recalculate summaries for edited boundaries using available run features; do not present the original range's score as the new range's measurement. Scores are comparable only within the same algorithm/settings version and are not probabilities.

### 6.3 Visual enrichment

For each chunk, choose the strongest separated audio events up to the preset limit and sample a ten-second window centered on each event, clamped to the source. Coalesce overlapping retrieval windows. Select the lowest supported video rendition at or below 480p and resize decoded frames to at most 320 pixels wide before comparison. Sampling fewer frames does not establish that fewer bytes were downloaded; measure transport separately.

Compare adjacent sampled frames using normalized mean absolute grayscale difference in `[0,1]`. A baseline difference of at least `0.20` is reportable visual-change evidence; include both frame timestamps and measurement. This detects change between samples, not an exact scene-cut timestamp. Require at least two valid frames. Do not change the audio score, candidate boundaries, or readiness based on late visual results.

Limit visual work to 15 seconds wall time per event window, 120 seconds total per run, and 256 MiB of downloaded visual payload when measurable. When a limit is reached, stop visual work and continue audio analysis with a reason. Use known bounded retrieval strategies; inability to establish safe retrieval disables this enrichment. Release raw frames after extracting metrics; thumbnail grids are not required.

### 6.4 Grouping and progressive stability

Merge retained audio event ranges when their gap is no larger than the configured merge gap and the gap has successful analysis coverage. Add configured context once to each merged group and clamp it to source bounds and nearest coverage-gap boundary. If padded groups overlap, union them. Do not merge across failed/unprocessed source intervals. A long quiet gap splits recommendations even if the resulting sections are under ten minutes.

If a resulting automatic range exceeds 30 minutes, repeatedly split at the lowest-scoring one-second bin between 20 and 30 minutes from the current start; choose the earliest tied bin. Split into adjacent half-open ranges without adding new padding at those artificial boundaries. If no eligible measured split bin exists, split at 30 minutes. Context and source-end truncation may produce shorter sections.

Publish after every completed chunk. A group whose future merge/context window is not fully covered is **provisional**. Finalize it once analyzed time passes its last event end by `max(merge_gap, context_before + context_after)`, or at a known coverage gap/source end. This includes look-ahead for otherwise separate groups whose padded context could overlap. For a long continuing group, freeze and finalize split prefixes once the complete split-search interval has been analyzed; only its trailing remainder stays provisional. Later optional visual evidence may be appended without changing a final range or audio score. At cancellation, candidates touching the unprocessed frontier remain provisional and are labeled incomplete.

Assign stable candidate IDs from the earliest contributing event; when provisional candidates merge, retain that ID and publish superseded IDs. User selection or editing creates a locked user-section snapshot. Later candidate changes do not move that section or alter a queued export. Show that newer evidence exists and allow explicit replacement. Preserve removal tombstones during the run so updates cannot recreate a dismissed recommendation.

Keep at most 500 visible automatic candidates. If more exist, retain the highest audio scores with source-time tie-breaking, show the omitted count, and retain coverage statistics. Never evict locked user sections. Each export accepts at most 100 user sections; excess selection is rejected with a clear limit.

## 7. Export and filesystem contract

### 7.1 Quality and range planning

List actual supported source heights, including 360p/480p/720p/1080p when present and nonstandard heights when needed. Best available means the highest supported SDR source height, then highest frame rate at that height, then the adapter's documented quality ranking. It is not a promise that unavailable/authenticated formats can be accessed. Record the exact chosen video/audio format IDs and their properties in the plan; refresh expiring transport URLs internally without exposing them to the browser.

Output quality refers to source resolution, not bit-for-bit preservation. Do not upscale. Preserve aspect ratio, padding odd dimensions to even dimensions if required by the output encoder. HDR-only sources are unsupported for export in the MVP; if SDR renditions exist, offer those with a clear scope label. A change in source duration, selected resolution, audio presence, or compatible rendition requires a new plan; do not silently substitute lower quality.

Plans accept 1–100 valid user-section IDs and expected revisions, one quality choice, and `separate`, `combined`, or `both`. Sort by start time then end time. Reject exact duplicate ranges. Separate mode preserves each selected range, including overlap, and reports duplicate footage in the plan. Combined mode uses the sorted union of overlapping or adjacent ranges, so footage occurs once. Both mode produces the selected separate files plus that combined union; the plan must show that combined duration can be less than the sum of separate durations. No reorder control is included.

The backend creates a bounded retrieval union and maps it to requested outputs. Cache source bytes within the job to avoid downloading overlapping footage twice. Reuse compatible normalized parts where possible; overlap boundaries may require additional encoding. An export plan is an immutable snapshot with an ID, content hash, and ten-minute acceptance expiry. Accepted jobs retain the snapshot while queued; recheck media capabilities and disk space on execution. Manual edits made later affect only future plans.

### 7.2 Output format and accuracy

The MVP always normalizes selected media to MP4 with H.264 video, `yuv420p`, square pixels, constant frame rate, AAC-LC audio at 48 kHz stereo when audio exists, and fast-start metadata. Use CPU encoding as the baseline. The default Faster CPU profile uses libx264 preset faster and CRF 18; the optional Smaller MP4 profile retains the original preset fast and CRF 20. Both use AAC 192 kbit/s. The Faster CPU profile was selected after three paired eight-second windows from the same source encoded 33–43% faster and yielded higher SSIM, with 18–20% larger files; these short tests are not a full-duration speed or subjective-quality guarantee. Record the profile in the accepted job and output sidecar, and disclose the size tradeoff. Choose one frame rate per plan from the probed source's nominal rational rate; when missing/invalid, use a disclosed 30 fps fallback. Use that rate and common dimensions for every combined segment. A video-only source produces video-only MP4; do not invent an audio track. A source with a missing/corrupt audio interval cannot silently lose audio in export.

Retrieve necessary keyframe/fragment context, map source timestamps to local media timestamps, decode and trim to the requested range, then reset output presentation timestamps. Do not assume remote input timestamps start at zero. The MVP deliberately favors predictable cuts over a stream-copy fast path: FFmpeg documents that input seeking with stream copy can preserve material before the requested position, whereas transcoding with accurate seeking discards that lead-in. [FFmpeg seeking documentation](https://ffmpeg.org/ffmpeg.html#Main-options)

For supported continuous-timestamp sources, the first/last included content must be within `max(100 ms, one output frame)` of each requested boundary. A separate file's duration must differ from its planned duration by no more than 250 ms; a combined file allows 250 ms per union segment. Measured A/V synchronization drift must be at most 100 ms at the beginning, middle, end, and joins on timestamped test fixtures. Corrupt timestamps/discontinuities that cannot meet these limits fail explicitly; do not remove source gaps or shift footage silently.

Concatenation must use matching stream parameters and normalized timestamps. A matching extension is insufficient: FFmpeg's concat demuxer requires compatible streams and time bases. Validate with ffprobe and decode checks before publication. [FFmpeg concat documentation](https://ffmpeg.org/ffmpeg-formats.html#concat)

### 7.3 Output publication, provenance, and persistence

On Windows, default to the per-user StreamScout exports and work directories under %LOCALAPPDATA%. The launcher accepts STREAMSCOUT_OUTPUT_DIR and STREAMSCOUT_WORK_DIR. Report unwritable output directories with an actionable error. Resolve roots once and reject nesting or equality between them. Browser requests cannot override the roots.

Use an ASCII source ID, range or `combined`, quality, and a unique export suffix in filenames. Do not trust source titles as paths. Respect Windows reserved names, invalid characters, path-length limits, and case-insensitive collisions. Never overwrite existing output files.

Write incomplete media to a job-specific staging directory on the output volume, with an application ownership marker. Validate codec/duration/decode health and prepare a JSON sidecar before publishing. Rename validated media atomically within the same volume; atomically publish its sidecar, then mark the file complete in the in-memory job registry. Atomic publication of two files is not assumed. On a crash between publication steps, retain the valid MP4 and report/reconstruct its sidecar from the staging manifest where possible; never delete that MP4 as abandoned temporary data.

The sidecar schema includes `schema_version`, canonical source URL/platform/ID, output filename/properties, creation time, source and output intervals for every concatenated piece, requested/actual quality, tool versions, and optional analysis settings/version. Sidecars are export provenance, not a project library. They persist with outputs. Downloads remain usable in the filesystem after restart even though the previous session's file-ID links no longer exist.

Before export, estimate source staging, normalized intermediates, selected output mode, and final-file duplication. Require estimated peak additional bytes plus a 2 GiB free-space reserve on each affected volume. For unknown bitrates, use a documented conservative estimate and label it; disk estimates are not size guarantees. Check free space during writes and stop safely before exhausting the reserve. A disk/write failure must not publish an incomplete file. Cleanup removes only owned staging artifacts and leaves every published file intact.

### 7.4 Export failure semantics

In separate/both mode, finalize each validated separate output independently. Continue other independent ranges after a terminal failure when safe. If any union segment needed by the combined output fails, do not publish a shortened combined file. A job with some successful requested outputs and some failed outputs is `partial`; with none successful it is `failed`. Both mode may therefore finish `partial` with valid separate files and no combined output. Cancelled jobs remain `cancelled` even if they contain completed files. Retry only failed units where retained staging permits, using the original snapshot and new attempt IDs; already completed outputs are not recreated or overwritten.

## 8. Architecture and component boundaries

### 8.1 Deployment and stack

Use React, TypeScript, and Vite for the UI; Python with FastAPI and Pydantic for the API; yt-dlp for platform extraction; FFmpeg/ffprobe for media processing; NumPy for measurements; and OpenCV headless for sampled frame comparison. Add SciPy only if an implemented feature needs it. PySceneDetect, VAD packages, Redis, Celery, a database, and WebSockets are not needed for the MVP baseline.

Run one API process and one supervised worker process. The worker executes one heavy job at a time and owns its media subprocesses. The API owns session state and receives bounded, typed worker messages. CPU analysis and blocking media I/O must not execute in the API event loop. Use a bounded job queue (one active job plus at most two waiting jobs); return a queue-full error beyond that. Analysis plus its bounded visual stage is one job. A queued export must show it is waiting for analysis; the user can cancel analysis to proceed sooner.

This supervised local process is an architectural decision, not a requirement imposed by FastAPI. Its background-task documentation distinguishes small in-process tasks from heavy computation; explicit supervision provides cancellation and isolation without adding a distributed queue. [FastAPI background tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/#caveat)

```mermaid
flowchart LR
    UI[Local React UI] <-->|REST and SSE| API[FastAPI: state and validation]
    API <-->|Bounded messages| Worker[Supervised Python worker]
    Worker --> Adapter[YouTube and Twitch adapters]
    Adapter --> Tools[yt-dlp and FFmpeg subprocesses]
    Tools <-->|HTTPS source access| Source[Platform media servers]
    Worker --> Analyze[Audio features and grouping]
    Worker --> Visual[Bounded visual comparison]
    Worker --> Export[Normalize and validate exports]
    Worker --> Temp[Owned temporary storage]
    Export --> Output[Persistent MP4 and sidecar]
```

### 8.2 Module responsibilities

| Module | Responsibilities and prohibited coupling |
|---|---|
| `api` | Typed REST/SSE, startup authentication, origin validation, revision checks; no direct media processing. |
| `sessions` | One active session, current snapshot, section locks, state transitions, cleanup requests. |
| `jobs` | Scheduling, cancellation tokens, process supervision, retries, bounded progress/events. |
| `sources` | Platform allowlist, canonical identity, metadata, capabilities, rendition resolution and refresh, source timestamp mapping. |
| `media` | Tested range acquisition, FFmpeg argument generation, probing/decoding, process progress, resource checks. |
| `analysis` | Pure measurements and score calculation, chunk ownership, coverage, deterministic algorithm version. |
| `recommendations` | Event grouping, provisional updates, stable IDs, suppression and user-section snapshots. |
| `exports` | Immutable plans, overlap rules, normalized encoding, validation, publication and provenance. |
| `storage` | Root containment, ownership manifests, safe staging, budget/free-space checks, cleanup. |
| `diagnostics` | Redacted logs, dependency versions, benchmark counters and actionable errors. |

Adapters must return structured metadata/capabilities, not raw yt-dlp dictionaries to the UI. Their minimum interface is `inspect(source)`, `probe_capabilities(source, rendition)`, `resolve_media(source, rendition)`, and `acquire_range(plan, cancellation, progress)`. Transport URLs are ephemeral internal values, never stable IDs. Use subprocess argument arrays, structured progress output, and bounded stderr capture; do not scrape localized progress text as the sole state source.

Use pinned and tested dependency versions recorded in lockfiles and diagnostics. Exact versions must be selected during Phase 0 against the target machine, rather than guessed in this specification. Document compatible Python, Node/build tooling, FFmpeg encoder availability, yt-dlp, EJS, and JavaScript runtime. Install trusted dependencies during setup; disable unsolicited runtime updates/plugin downloads and implicit user yt-dlp configuration that could change output paths or load hooks. Provide an explicit documented update/retest procedure when platform compatibility changes.

### 8.3 State ownership and cleanup

Keep session/job/section state in API memory with an increasing session revision. Write small ownership manifests in temporary directories for cleanup and export publication recovery, not for automatic project restoration. On startup, acquire a single-instance lock, inspect orphaned owned work, remove safe stale intermediates, and start an empty session. If ownership or path safety is uncertain, leave the directory and report it. Do not broadly delete a user's temp directory.

Browser disconnection does not cancel jobs. Explicit reset first prevents new scheduling, cancels/waits for all owned processes, then removes that session's temporary files and clears memory. A cleanup failure leaves a reported pending-cleanup record and can be retried; it must not fall back to deleting a broader path. Never delete output roots or follow junctions/symlinks during cleanup. Windows Job Objects or equivalent process-tree ownership must terminate worker descendants on cancellation and parent exit.

## 9. Lifecycle, errors, and recovery

### 9.1 States

Session states: `inspecting -> ready | failed`; any active session can enter `closing -> closed`. Analysis/export jobs have independent states; a session remains ready for review while a job runs. Creating another session while one exists returns a conflict until explicit reset.

Job transitions: `queued -> running -> succeeded | partial | failed`; `queued | running -> cancelling -> cancelled`. `retrying` is a stage of `running`, not an unbounded new state. Every job has exactly one terminal state per attempt. Repeated cancel requests are safe. Cancelling a queued job does not start a worker. Restart interrupts all previous jobs; the new process does not pretend they completed.

Analysis is `succeeded` when the entire audio timeline has measured coverage, even with zero candidates or unavailable optional visual evidence. It is `partial` when some audio intervals failed and others succeeded, and `failed` when no usable audio interval succeeded. Store visual degradation separately. `completed_ms` counts attempted timeline; `analyzed_ms` counts successful union coverage. A 100% attempted bar with gaps must display “Completed with gaps.”

Chunk states are `pending`, `running`, `succeeded`, `failed`, or `cancelled`; already published results survive later chunk failure. Evidence and coverage are keyed by source interval to prevent double counting on retry. Explicit retry of failed chunks recomputes affected automatic groups with supersession events while respecting locked user sections.

### 9.2 Retry and timeout policy

Use at most three total automatic attempts per operation: initial attempt, then delays of approximately 2 and 5 seconds with bounded jitter. Honor `Retry-After`; if the requested wait exceeds 60 seconds, stop automatic retry and show a retry-later error. Do not retry authentication/DRM restrictions, invalid URLs/ranges, unsupported formats, or disk permission failures automatically. On a likely expired media URL, resolve fresh metadata once within the attempt budget and verify source identity/duration and selected format properties.

Use a 60-second inspection deadline, a 30-second network/no-output inactivity deadline where applicable, and a five-minute per-chunk audio deadline. Export has a 30-second network inactivity deadline but no ten-minute total limit; transcoding can be slower than playback. Detect a stalled encoder only when its media progress has not advanced for 120 seconds. Apply tighter visual deadlines from section 6. Cancellation must interrupt waiting/backoff too. A cancelled process gets up to five seconds for graceful termination, followed by process-tree termination.

If a chunk fails, mark its interval as a gap and continue at the next chunk only if a validated seek/reconnect strategy exists. Otherwise end analysis as partial/failed with a source-retrieval explanation. Do not imply subsequent coverage was analyzed when it was unreachable.

### 9.3 Error contract

Errors carry `code`, safe `message`, optional `job_id`/`range_ms`, `retryable`, suggested `action`, and `diagnostic_id`. Initial codes include `UNSUPPORTED_URL`, `SOURCE_UNAVAILABLE`, `ACCESS_REQUIRED`, `LIVE_UNSUPPORTED`, `DURATION_REQUIRED`, `SOURCE_TOO_LONG`, `NO_AUDIO`, `FORMAT_UNAVAILABLE`, `RANGE_UNSUPPORTED`, `RATE_LIMITED`, `NETWORK_TIMEOUT`, `MEDIA_CHANGED`, `DEPENDENCY_MISSING`, `DECODE_FAILED`, `ENCODE_FAILED`, `OUTPUT_VALIDATION_FAILED`, `DISK_LOW`, `WRITE_FAILED`, `QUEUE_FULL`, `REVISION_CONFLICT`, and `CLEANUP_PENDING`.

Messages explain the affected operation and next step. Full signed URLs, cookies, authorization headers, raw extractor dumps, and subprocess command lines containing secrets must not reach UI errors or logs. Keep a bounded redacted diagnostic log, with default rotation at five files of 5 MiB and no default telemetry.

## 10. API and data contracts

### 10.1 REST surface

Use JSON under `/api/v1`; validate all bodies server-side and publish an OpenAPI contract. Unknown fields and non-finite/fractional millisecond values are rejected. Long work returns `202 Accepted` with a job ID and status URL. Reads return `200`; invalid content `422`; state/revision/queue conflicts `409`; unknown IDs `404`; invalid local authentication `401/403`; failed preconditions such as stale plans `412`. Starting media work must never hold the request open until processing completes.

| Method / route | Request and result |
|---|---|
| `GET /health` | Minimal liveness only; no sensitive local information. |
| `GET /api/v1/diagnostics` | Authenticated dependency versions, readiness, and output/working-root health. |
| `GET /api/v1/session` | Current full session snapshot or `null`; supports reconnect. |
| `POST /api/v1/sessions` | `{source_url}` -> session and inspection job IDs; conflicts if a session exists. |
| `GET /api/v1/sessions/{id}` | Metadata, capabilities, coverage, job summaries, settings, sections, and revision. |
| `POST /api/v1/sessions/{id}/analysis` | `{settings, replace_confirmed, degraded_retrieval_confirmed}` -> analysis job; validates latest capability plan. |
| `GET /api/v1/sessions/{id}/events` | Authenticated SSE events with monotonic IDs and snapshot recovery. |
| `GET /api/v1/sessions/{id}/sections` | Candidate/user-section collection and current revision. |
| `POST /api/v1/sessions/{id}/sections` | Manual range or candidate snapshot, optional selection -> user section. |
| `PATCH /api/v1/sessions/{id}/sections/{section_id}` | Boundaries/selection plus `expected_revision`; returns new revision or conflict. |
| `DELETE /api/v1/sessions/{id}/sections/{section_id}` | Revision-checked removal/tombstone; retains queued export snapshots. |
| `POST /api/v1/sessions/{id}/export-plans` | Section IDs/revisions, quality ID, mode -> planning job; completed job contains immutable plan. |
| `GET /api/v1/export-plans/{plan_id}` | Plan, resolved ranges/quality, estimate, capabilities, expiry/hash. |
| `POST /api/v1/sessions/{id}/exports` | `{plan_id, plan_hash, idempotency_key}` -> queued export job. |
| `GET /api/v1/jobs/{job_id}` | State, stage, progress, coverage/errors, completed output IDs. |
| `POST /api/v1/jobs/{job_id}/cancel` | Idempotent cancellation request -> current/cancelling state. |
| `POST /api/v1/jobs/{job_id}/retry` | Failed chunk/output IDs -> new attempt; terminal job and retained session required. |
| `GET /api/v1/outputs/{output_id}` | Authenticated completed file by registry ID, with HTTP range support; never arbitrary paths. |
| `POST /api/v1/sessions/{id}/reset` | `{expected_revision, discard_confirmed}` -> cleanup job; cancels work before deleting owned temporary data. |

Creation/start/retry/reset operations use client-generated idempotency keys scoped to the running session (session creation is scoped to the backend instance). Repeating a key with the same body returns the same result; a changed body returns a conflict. Record at most 1,000 such results per session; when full reject new operations with an explicit limit instead of silently evicting keys that could duplicate exports. Request bodies are capped at 256 KiB.

### 10.2 Events and reconnect

Each SSE event carries `{event_id, session_id, session_revision, job_id?, type, occurred_at, payload}`. Event types include `job.updated`, `coverage.updated`, `candidate.upserted`, `candidate.superseded`, `section.updated`, `output.completed`, and `session.closing`. Treat delivery as at-least-once: clients deduplicate by event ID and apply only newer object revisions.

Send a heartbeat every 15 seconds and retain the latest 1,000 events in memory. A valid `Last-Event-ID` permits replay; an expired/unknown ID triggers `snapshot.required`, followed by snapshot fetch and replay from its revision. Opening the first event stream without an ID also requires a snapshot. Implement snapshot/subscription ordering so intervening events cannot be lost. On repeated SSE failure, poll the snapshot every two seconds while showing reconnect status. Use an authenticated fetch-based SSE client or equivalent that carries the startup token; never put tokens in event URLs. Backend restart changes its instance ID and forces the UI to discard stale session references.

### 10.3 Core schemas

| Entity | Required fields and invariants |
|---|---|
| Session | `id`, `backend_instance_id`, `revision`, canonical source/platform/ID, nullable pre-inspection metadata, `duration_ms` once ready, capabilities, `created_at`, status, current run/jobs. |
| Format choice | Opaque ID, height/width, rational fps where known, codec/dynamic range, audio pairing, availability/probe status, bitrate estimate and provenance. Raw signed URLs remain internal. |
| Analysis run | ID, immutable settings, algorithm version, source snapshot, successful/failed intervals, chunk records, active/attempted milliseconds, visual budget/use and degradation reasons. |
| Candidate | ID/revision/run, `start_ms`, `end_ms`, audio score or null, active-bin density, coverage, evidence list, provisional/final state, superseded IDs. |
| User section | ID/revision, optional origin candidate/run ID, boundaries, selection, manual/adjusted/locked flags, score/evidence coverage for current boundaries. |
| Evidence | Type, source interval/timestamps, measured values/units, detector version, availability; at most 20 strongest display items per candidate, full bin data stays internal. |
| Job | ID/type/attempt, state/stage, queue position, timestamps, progress numerator/denominator or null, retry count, bounded errors, completed output IDs. |
| Export plan | ID/hash/expiry, immutable section snapshots, separate ranges and combined union, resolved formats/output settings, transfer/storage estimates with method, warnings, source identity/duration. |
| Output | Opaque ID, export job ID, safe filename, actual bytes/duration/codecs, sidecar reference, validation status, publication time; internal resolved path is never accepted from the browser. |

All durations are derived from boundaries, not independently editable. Selections and exports must reference the same source/session. Settings and codec choices use enumerations or bounded numeric fields, never free-form command flags. NaN, infinities, negative/overflow times, duplicate IDs, and extra filesystem/command fields are rejected.

## 11. Non-functional and security requirements

### 11.1 Quality requirements

| ID | Requirement and verification |
|---|---|
| NFR-01 Performance | Benchmark one-hour and eight-hour sources. Report inspection time, first provisional/final candidate time, audio completion time, visual overhead, transfer method/bytes, and export time separately. The eight-hour/ten-minute target is non-gating. |
| NFR-02 Resources | On the documented 16 GB Windows reference machine, aggregate backend/worker/media-child peak resident memory must stay below 3 GiB during Balanced analysis of eight hours. Keep no more than two decoded core chunks in memory. Default FFmpeg thread cap is four or available logical CPU count, whichever is lower; GPU optional. Record export memory separately. |
| NFR-03 Usability | Complete the default workflow without expert tuning; meet section 5 keyboard/status rules. Surface capability and coverage limits before they affect an export. |
| NFR-04 Reliability | State/control API p95 response below 500 ms over 100 local requests during analysis, excluding media transfers/probe completion. Cancel acknowledgment within one second and owned process termination within ten seconds under normal OS operation. Test reset/failure races and partial output preservation. |
| NFR-05 Privacy | Process locally; no analytics, AI calls, or externally hosted UI assets. Platform/CDN requests necessarily expose network/source-access information to those services; local-first is not offline. External source links open only on user action. |
| NFR-06 Maintainability | Enforce section 8 module boundaries, typed contracts, deterministic detector versioning, pinned dependencies, redacted diagnostics, and unit/integration/Windows smoke tests. |
| NFR-07 Compatibility | Windows 11 x64 and current stable Edge/Chrome are release targets. Document tested hardware/browser/tool versions. CPU-only operation is required; no assumption about the unspecified NVIDIA model/VRAM. |
| NFR-08 Truthfulness | Label measured acoustic/visual change and partial coverage; never claim semantic understanding, laughter recognition, guaranteed entertainment, exact network savings, or a fixed processing time. |
| NFR-09 Storage | Analysis scratch use must remain below 2 GiB through streaming/rolling eviction; optional visual payload is separately limited under section 6. Export staging is estimated per job and bounded by available disk plus reserve. Raw media is not a permanent cache. |
| NFR-10 Security | Apply the local-service, input, process, and filesystem controls below and verify adversarial cases in AT-17. A localhost bind alone is insufficient. |
| NFR-11 Reproducibility | Identical fixtures/settings produce identical integer scores, event ranges, and grouping; commit algorithm/settings versions and fixture expectations. Use a defined rounding rule across implementations. |

### 11.2 Local service protection

Bind to `127.0.0.1` only by default and validate the exact loopback Host/port. Do not expose a LAN listener or allow wildcard CORS. Serve built UI/API from the same origin. A development Vite origin may be explicitly allowlisted. Reject unexpected Origin headers on state-changing requests and require JSON plus the per-launch authentication token for every non-health API and media/SSE access. No state-changing GET routes.

Generate a cryptographically random token at launch, pass it in the initially opened URL fragment, remove the fragment immediately in the UI, and retain the token only in that tab's session storage. Do not log it or put it in query strings/referrers. Store it only in backend memory; restart invalidates it. Protect against arbitrary external websites invoking the local app; this is not a defense against malware already controlling the user account. Use a restrictive content security policy and render remote titles/descriptions as text, not HTML. Cache optional thumbnails only through the validated source adapter; do not load third-party scripts/fonts.

### 11.3 Input, subprocess, and filesystem controls

Only the application’s YouTube/Twitch adapters may create media inputs. Do not expose a generic URL fetch/proxy or arbitrary yt-dlp extractor. Restrict remote protocols to HTTPS/HTTP as needed by approved platform media; reject supplied local paths, private/loopback/link-local IP destinations, and untrusted manifest references. Validate initial URLs, redirects, and manifest-referenced media against the adapter's tested public platform/CDN origins. If direct-tool fetching cannot enforce those restrictions for a strategy, mediate its requests through a validating transport or disable that strategy; simple front-door URL checks must not be represented as complete SSRF protection.

Invoke tools without a shell, with absolute trusted executable paths and argument arrays. Ignore ambient yt-dlp configuration/plugins and do not accept arbitrary executable, output-template, filtergraph, or downloader flags from HTTP. Bound metadata/manifest sizes, subprocess output, request counts, retries, and execution time. Use only necessary codecs/protocols and keep tools updated through a tested release process.

Generate filenames/IDs server-side. Validate resolved paths remain under their intended roots; reject reparse-point/junction escapes. Cleanup verifies ownership and containment immediately before deletion, after workers stop. API reads resolve only known completed output IDs, never browser-supplied paths. Native reveal-folder support is optional and must use a validated output ID, not a command string. Logs and exports omit transport credentials.

## 12. Development scope and delivery gates

Implement in this order. Each gate has observable evidence; elapsed-time estimates should follow the media spike, not precede it.

| Phase | Deliverables | Exit evidence |
|---|---|---|
| 0 — Media feasibility | Dependency checklist and version pins; YouTube/Twitch capability probes; audio retrieval; late-range download; normalized MP4; byte-measurement approach | Reproducible report for both platforms with successful late seek and explicit limitations. Stop support expansion if either required platform cannot meet the access/range contract. |
| 1 — Local vertical slice | Same-origin React/FastAPI, startup protection, source inspection, one manual range, supervised export, separate MP4, persistent output | End-to-end source-to-valid-file smoke test on Windows; cancellation and output containment already work. |
| 2 — Audio discovery | Sequential/chunk processing, deterministic features/grouping, partial coverage, progressive SSE and snapshot recovery | Synthetic fixture tests plus a real source producing provisional results before audio completion; memory remains bounded. |
| 3 — Review and visual enrichment | Presets/custom bounds, stable edits/selections, manual ranges, source links, bounded visual evidence | Late updates do not overwrite user work; visual failure/budget exhaustion preserves usable audio results. |
| 4 — Export completion | Immutable plans, all quality choices, overlap rules, separate/combined/both, timestamp normalization, sidecars and atomic publication | Cut/concat/codec/overlap tests, partial failure and disk-low tests, real-source playback checks. |
| 5 — Release hardening | Security and cleanup checks, browser reconnect, retry/cancel/reset races, one/eight-hour benchmarks, Windows setup/launcher docs | All mandatory acceptance rows pass; residual platform/content limitations and measured performance are documented. |

Required repository deliverables at implementation completion: frontend/backend source, dependency lockfiles, Windows README and launcher, dependency diagnostic command, automated offline tests, integration smoke procedure, benchmark/capability report, sample export sidecar schema, and this SRS updated for approved changes. No implementation, tests, or benchmark results are claimed by this document revision.

The user’s exact CPU generation, GPU, network speed, and downstream clipping application remain environment facts to record during Phase 0. They do not prevent a CPU-based baseline. Do not promise compatibility with an unidentified clipping product beyond the specified MP4 format; test that product when it is identified.

## 13. Acceptance and verification matrix

Automated offline fixtures must cover correctness without depending on disappearing public VODs. Use synthetic timestamped A/V fixtures for cuts/sync, controlled HTTP/segmented sources for transport failure tests, and representative public platform smoke tests for release capability. Local fixtures are test inputs only; they do not add a user upload feature.

| Test | Required result | Traceability |
|---|---|---|
| AT-01 Source validation | Accept documented URL variants and a watch URL containing a playlist parameter as one video. Reject live/playlist-only URLs, deceptive hosts, ports/userinfo, private targets, missing duration, >24 h sources, and non-video media. Missing thumbnail/title uses fallback. | FR-01, FR-02, NFR-10 |
| AT-02 Platform feasibility | One public YouTube and Twitch source each complete metadata, analysis-audio access, a late 60-second partial retrieval and playable normalized export. Record actual protocols/tool versions/transfer method. Unsupported formats fail without full-source fallback. | FR-02, FR-14, FR-19, FR-23; sections 3/12 |
| AT-03 Audio correctness | Silence yields zero activity; controlled rises/transients yield expected integer scores. Events straddling 120-second chunk boundaries appear once; scores match whole-fixture computation. No semantic labels appear. | FR-04, FR-05, NFR-08, NFR-11 |
| AT-04 Settings | All presets have valid bounded settings; Balanced starts without tuning. Sensitivity affects fixture detections predictably. Invalid ranges/disabled-signal combinations fail validation; a running run's settings stay immutable. | FR-03, NFR-03 |
| AT-05 Grouping | Verify gap/context/split rules, source boundaries, no crossing gaps, no forced ten-minute minimum, no automatic range over 30 minutes, and deterministic ties. Provisional results precede completion on an early-activity fixture. | FR-04, FR-09, NFR-11 |
| AT-06 Visual evidence | Controlled changed frames produce evidence; identical frames do not. Audio candidates survive disabled visuals, no video access, fewer than two frames, time/byte-budget exhaustion, and decoder failure. No whole-source visual retrieval occurs. | FR-08, FR-10, NFR-09 |
| AT-07 Review and editing | Add/manual-edit/select/remove valid ranges; reject negative/inverted/out-of-bounds/<1 s ranges and stale revisions. Continuing analysis cannot move a locked selection, restore a dismissed candidate, or change queued plans. | FR-10, FR-11, FR-22, FR-24 |
| AT-08 Preview and no-audio behavior | External timestamp link reflects current section start. No background preview download. No-audio source blocks automatic analysis but permits manual export when capable; silent/muted and failed intervals display distinctly. | FR-02, FR-10, FR-12, FR-22 |
| AT-09 Quality and output | Only real supported heights are selectable; Best resolves deterministically; unsupported/HDR-only choices fail. Export contains H.264/yuv420p and AAC when source audio exists; no upscale or silent quality downgrade. | FR-13, FR-14, FR-23 |
| AT-10 Cut and sync accuracy | Timestamped fixtures with separate tracks, non-zero starts, VFR, and keyframe-boundary cuts meet section 7 boundary/duration/sync limits; uncorrectable discontinuities fail. Check decoded start/middle/end content, not just duration metadata. | FR-14, FR-15, NFR-07 |
| AT-11 Output modes and overlaps | Separate preserves selected overlaps; combined contains the union once in source order; both produces both definitions without duplicate retrieval. Combined normalized streams play through joins. Sidecar mappings match source/output offsets. | FR-15, FR-24, FR-25 |
| AT-12 File persistence and publication | Existing files are never overwritten. Reset/restart preserve published MP4s/sidecars. Crash before/during publication never marks a partial MP4 complete; crash between media/sidecar publication preserves valid media and recovers/reports provenance. | FR-16, FR-17, FR-25, NFR-04 |
| AT-13 Cancel, queue, and reset | Cancel queued/running/backoff jobs; verify acknowledgment/process limits, no orphan subprocesses, queue-full error, and no scheduling after reset begins. Confirmation identifies lost selections/jobs; completed files survive all paths. | FR-17, FR-20, NFR-04 |
| AT-14 Reconnect and revisions | Reload a tab during processing; restore exact current state. Reconnect within/outside SSE replay buffer, tolerate duplicates and race with snapshot, and recover by polling. Backend restart invalidates stale session/token. | FR-21; section 10 |
| AT-15 Recovery and partial success | Inject rate limits, expired URLs, corrupt chunks, network stalls, changed media, and one failed output. Retries stay bounded; coverage gaps remain visible; partial jobs preserve completed artifacts; combined output is never silently shortened. | FR-18, FR-20; section 9 |
| AT-16 Capacity and diagnostics | Missing runtime/solver/FFmpeg encoder, unwritable root, low disk, excessive cache, or unknown transfer estimate has the specified clear outcome. During eight-hour Balanced analysis, peak memory <3 GiB and scratch <2 GiB; API meets responsiveness target. | FR-23, NFR-02, NFR-04, NFR-09 |
| AT-17 Local security | Reject hostile Origin/Host, missing token, traversal/reparse escapes, arbitrary command fields and disallowed media redirects/protocols. Verify no LAN listener, shell interpolation, credential logs, unintended telemetry, or output deletion. | FR-19, NFR-05, NFR-10 |
| AT-18 Usability | Complete keyboard-only default inspection/review/export at 1280×720, with visible focus/errors, meaningful progress, source limitations, and output location. No expert signal settings are required. | NFR-03, NFR-07, NFR-08 |
| AT-19 Real-source benchmark | Run at least one approximately one-hour and one approximately eight-hour source on each platform; if a suitable public source is unavailable, report the missing gate rather than invent results. Record environment, format, wall time, first result, bytes/method, memory, scratch peak, coverage, selected/exported duration, and encoding time. | NFR-01, NFR-02, NFR-06, NFR-07 |
| AT-20 Limits and idempotency | Exercise 500-candidate retention, 100-section export limit, event replay bound, queue bound, and idempotency capacity. Duplicate clicks never duplicate a job/file; omitted candidates and resource limits are visible. | FR-04, FR-15, FR-24; sections 6/8/10 |

For AT-19, document representative content types (conversation, loud gameplay/music, and quiet activity) and manually inspect a small annotated set of high/low activity windows. Report what the heuristics miss and the fraction of source duration selected. Do not convert subjective entertainment judgments into an unsupported accuracy percentage. Threshold calibration must not use the same fixtures as the only final evaluation set.

## 14. Residual risks and change control

| Risk | Consequence | Required response |
|---|---|---|
| Platform extraction/authentication changes | A public source or entire adapter may stop working | Capability checks, pinned tested versions, explicit compatibility update; never promise permanent access. |
| Remote seeking downloads excessive bytes | Savings or target runtime may not materialize | Measure Phase 0 behavior; disable inefficient strategies instead of full-source fallback. |
| Audio signal is a weak relevance proxy | Quiet valuable moments are missed; loud irrelevant moments selected | Measured labels, manual ranges, sensitivity control, representative evaluation. |
| First-minutes visual budget exhausts on long sources | Later candidates lack visual evidence | Display per-candidate availability; visual coverage is enrichment only. |
| Re-encoding high-resolution long sections is slow | Export can dominate total workflow time | Separate export timing/progress; CPU baseline, no fixed export ETA; future GPU optimization only after measurement. |
| Source expires or changes mid-job | Retry cannot preserve exact planned output | Revalidate identity/properties and fail/replan; preserve earlier valid files. |
| Dependency/network limitations on byte accounting | Live bandwidth cannot be stated precisely | Label payload versus estimates versus unknown; benchmark with explicit measurement method. |
| User hardware and clipping-tool requirements unknown | Performance/compatibility beyond generic MP4 unverified | Record environment and test downstream importer when available; no fabricated guarantee. |

No unresolved product-choice placeholder blocks the baseline. Remaining unknowns are empirical gates: exact dependency versions, platform access/seek behavior, calibrated detector usefulness, hardware performance, and downstream importer compatibility. Failure of a gate requires a documented adjustment; it does not authorize removing a required platform, weakening privacy constraints, or claiming a benchmark passed.

External references were consulted on 25 November 2026. They describe tool behavior at review time; platform details must be rechecked when implementing. Architecture, numerical defaults, resource budgets, and test thresholds in this SRS are StreamScout design decisions, not promises made by those tools.

**End of SRS**


