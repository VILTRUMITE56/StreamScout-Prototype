# Regression and performance verification plan
Date: 2026-11-25. This is an execution plan, not a claim these tests passed.

## Audit measurements already available
The audit ran only read-only artifact probing and in-memory scoring checks (AUDIT_REPORT.md). No source tests were added, test suite/build rerun, live source downloaded, service mutated or dependencies installed.
- User MP4: 1427 s requested versus 1409.533333 s actual, 828,956,726 bytes, H.264 1080p, AAC stereo 44100 Hz.
- Synthetic 120 s float PCM scoring: 0.1477 / 0.1706 / 0.1554 s; median 0.1554 s. This excludes creation/decode/network and is not a full analysis benchmark.
- Short-buffer crash reproduced at 160 and 319 samples.
Historical platform smoke results in CURRENT_PROGRESS.md are not new audit measurements.

## Required regression matrix
| Area / finding | Test design | Acceptance |
|---|---|---|
| Cut/length/normalization A01–A04 | Synthetic visible frame timecodes plus synchronized audio impulses; keyframes every several seconds; cuts before/on/after GOP boundaries, nonzero PTS, separate tracks, VFR, odd dimensions, 44.1 kHz/mono, video-only, source end and discontinuities | First/last content within max(100 ms, one output frame); duration within 250 ms per range; A/V drift <=100 ms at beginning/middle/end/joins. H.264/yuv420p/SAR1/CFR and AAC-LC48k stereo where audio exists; exact dimensions/quality policy. Unrepairable sources fail before publication |
| Existing failure A01 | Probe existing user artifact read-only against adjacent sidecar; do not alter/delete it | Validation rejects 17.466667 s shortfall. Do not claim the file has missing first versus last frames without content comparison |
| Scoring A09/A10 | Lengths 0,159,160,319,320, one-second ±1 sample, 120-second ±1; transients straddling each second/chunk; silence, changing baseline, partial bins, gaps | No crash; known frame counts, half-up rounding, exact ownership and chunk/reference equivalence; history reset after gaps; no false full coverage |
| Grouping | At threshold, >=85 singleton, two active bins separated by 2 versus 3 inactive bins; merge/context/gap boundaries; 20–30 minute minima/ties; >500 candidates | SRS 6.2/6.4 semantics, deterministic stable IDs, no cross-gap union, 30-minute max, omitted count and locked sections retained |
| Jobs A12/A13 | Large result exceeding pipe capacity, empty result, crashed child, spawn failure, full progress queue, cancellation during extraction/retrieval/encode/publish and reset | Bounded acknowledgment and eventual terminal state; no deadlock/orphan descendant; result drained before join; cleanup only after verified tree exit; no scheduling while closing |
| Storage A14 | Controlled owned temp volumes/fixtures: low space, write failure, sidecar failure, filename collision, crash after media rename, junction/symlink escape | 2 GiB reserve per affected volume; no partial publication/overwrite/deletion of completed files; recover/report sidecar; refuse unowned/reparse cleanup |
| Transport A07/A15 | Controlled HTTP range/fragment server: redirects to loopback/private targets, ignored Range, stalled socket, partial fragment, 403/404/429/5xx, expired URL, discontinuity and unsupported manifest | Enforced destination checks on every hop, bounded retries/backoff/deadlines and payload; no implicit whole-source fallback, wrong identity or silent gap removal |
| API A16/A17 | Unauthorized/hostile Host/Origin; oversized Content-Length and streamed/chunked bodies; stable key replay/conflict; stale section/plan revisions; limits and queue full | Correct structured errors, bounded memory, one job/file for repeated accepted operation, no unvalidated command/path fields |
| Browser A18/A19 | Slow/reordered snapshots, tab reload, new session during old fetch, duplicate Save clicks, existing/missing MP4, ticket expiry and renewed resume, forbidden file path, keyboard flow | Authoritative latest session, no duplicate receipt rows, native download visible without blob buffering, clear handoff/error status, secured attachment range access |
| Analysis/visual | Decode stall, truncated successful decode, missing audio, optional visual unavailable/timeout/budget exhaustion | Coverage gaps explicit; manual video-only export works; visual failures never discard audio candidates |
| Multi-range | Overlap/adjacency, duplicates, combined joins and failed union piece | Separate preserves requested overlaps, combined union once in order; mappings correct; no shortened combined publication |

Existing tests in backend/tests cover basic URLs, revisions, API auth/export file, silence/activity, split choices and output-watch stalls. They do not establish the above full matrix. Extend these by behavior; add media fixtures and Windows ownership integration coverage rather than mirroring function internals.

## Authorized benchmark matrix
Use completed public recordings the owner is authorized to process, from both YouTube and Twitch. Record URL/video ID, rights/permission note, duration, retrieval date and capability; no cookies/private media/DRM bypass. Availability is not an authorization claim. If a suitable source is unavailable, record an unmet cell.

For each platform and each source length **10 minutes, 1 hour, 4 hours, 8 hours**:
- Full audio analysis with fixed Balanced settings; visual off baseline, then enabled only after visual implementation. Label combined A/V fallback separately.
- Export a 60-second range near 10%, 50%, and 90% of timeline. On sources >=1 hour, also export a 20-minute middle range and a near-end 20-minute range. For 10-minute sources, use a five-minute range instead.
- Compare an available 360p rendition and Best available in separate cohorts; optimization A/B comparisons must use the same actual format IDs, height/FPS/audio and interval. Do not attribute lower-resolution gains to optimization.
- One full-source export on the 10-minute authorized case is a useful reference; avoid automatic whole-source exports for long sources.
- Initial capability pass once per cell; three measured runs for selected viable baseline/optimized pairs with balanced run order. Label fresh versus reused data; never destructively purge unrelated OS/browser caches. Report every attempt and failure, not just fastest successful runs.

Do not start this large matrix during an audit-only task. Live benchmarks incur time/bandwidth; execute under the implementation's approved benchmark scope.

## Measurement specification
Before each run record OS/CPU/logical cores/RAM/GPU (informational), storage/volume/free space, power profile, background load, Python/Node/media-tool/package versions, app revision or source hashes, source facts, actual codecs/protocol and downloader. Capture application and child-process CPU seconds and aggregate peak working set at ~1-second intervals; record sample interval and transient-peak limitation.

Retain these fields per attempt:
`run_id, platform, source_id, source_duration_ms, range_start_ms, range_end_ms, format_ids, height, fps, mode, cache_state, queue_s, extraction_s, retrieval_s, decode_s, scoring_s, grouping_s, encode_s, validation_s, publication_s, browser_copy_s, total_s, first_candidate_s, payload_bytes, wire_bytes_if_measured, cpu_seconds, peak_tree_rss_bytes, peak_scratch_bytes, disk_read_bytes, disk_write_bytes, output_bytes, output_duration_ms, quality_metrics, status, error_code, retry_count`.

Define total from user submission to published validated file; report queue-excluded total separately. Measure browser copy separately. For overlapped stages report wall spans and overlap explicitly; their sums need not equal total. Payload throughput = measured payload bytes / retrieval wall seconds; wire throughput may include TLS/retries and must be labeled separately. File growth is neither. If tooling cannot attribute bytes to this job, record unknown, not guessed throughput. General internet speed tests are context only.

Assess quality at equal planned output using decoded start/middle/end content, audio sync and codec properties. For encode variants, compare aligned decoded frames with PSNR/SSIM where available and human spot review; these metrics do not replace SRS boundary checks. Record output size and actual rendition. Stream-copy packet equivalence does not prove interval correctness.

For each cohort report median/min/max of three trials, all raw results, success/attempts and failure categories, and paired before/after total/stage changes. Do not calculate meaningful p95 from three samples. Release also requires SRS eight-hour analysis peak RAM <3 GiB and scratch <2 GiB, responsive API, explicit export disk reservations and all AT-01–AT-20 checks. Measure CPU/network/disk saturation before selecting a tuning strategy.

## Commands for the implementation phase
Existing command shapes, to run after approved changes and with available environments:
- `.venv/Scripts/python.exe -m pytest backend/tests -q`
- `.venv/Scripts/python.exe -m ruff check backend`
- `npm.cmd --prefix frontend run build`

No frontend/browser test runner is currently declared in frontend/package.json; adding one must be explicit in the implementation task. Live platform tests remain separate from deterministic offline tests. New benchmark scripts/reports must keep source tokens and signed URLs out of retained logs.
