# Download diagnosis and optimization

## Measured long export, 26 November 2026

The app completed YouTube export job `b9ea5375-2025-496e-b20c-702c7ae04ac7` for 18,215,000–19,442,000 ms (20:27) at the selected 1080p height. Its output is 972,960,412 bytes. The recorded total was 2,388.203 s (39:48.203): acquisition 862.016 s (14:22.016), encoding 1,525.141 s (25:25.141), validation 1.031 s and publication 0.015 s. Encoding accounts for about 64% of this successful run's total, so tuning retrieval alone could not remove most of this run's delay. The acquisition timer still includes extractor work and source probing; these values are neither wire-byte counts nor a controlled same-quality before/after benchmark. Output validation passed, but independent source-content alignment on this live range was not measured.

New result telemetry separates range retrieval from local source probing and records observed temporary-file growth timing/peak bytes for future exports. The Jobs UI displays the two acquisition sub-stages when present and retains the old label for historical jobs. It never calls temporary-file growth network throughput. A same-session request for the same source/range/height now returns an existing queued/running job or a published job whose MP4 and sidecar still match, avoiding a needless repeat acquisition and encode. This does not accelerate the first export. A live request for the completed 1080p range returned the existing successful job; the original file remained readable through HTTP 206 for a one-byte range after app activation.

Date: 2026-11-25. Read with AUDIT_REPORT.md findings A01–A08, A12–A16 and A19.

## What is actually slow?

The user-visible Save MP4 operation includes queue wait, extraction, remote retrieval, local encoding, validation and publication. Download MP4 then transfers the completed file from localhost to the browser's destination. The latter is already implemented as native attachment streaming; there is no current response.blob() full-file buffer.

A historical long export has no retained stage durations or network counters. Its actual dominant bottleneck is **unresolved**, not proven to be the internet. Confirmed costs are:

- repeated yt-dlp extraction for inspection, analysis, each export and retries;
- serial range acquisition followed by full selected-range libx264 fast/CRF20 encode;
- scratch writes/readback, MP4 faststart processing and an optional second local browser copy;
- whole-range restart after any retrieval ScoutError;
- queue delay when another heavy job is active.

The saved 23:47 selection is actually 23:29.533. Do not compare throughput using a shortened output as a successful performance result.

## Current pipeline and instrumentation points

| Stage            | Exact implementation                                                                     | Measure separately                                                                                                                   |
| ---------------- | ---------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| Wait             | backend/src/streamscout/jobs/supervisor.py: submit, \_start_next                         | submitted_at, started_at, queue wait                                                                                                 |
| Resolve/retrieve | backend/src/streamscout/media.py: get_section, run_with_output_watch                     | extraction/manifest time, chosen format IDs/protocol/downloader, first payload, retrieval end, attempts, payload bytes if observable |
| Encode           | backend/src/streamscout/media.py: export_one, run_ffmpeg_with_progress                   | decode/encode wall time, output media time, speed, CPU seconds, max RSS including children                                           |
| Validate/publish | backend/src/streamscout/media.py: probe, export_one                                      | probe/decode checks, publication time, bytes, reserve/peak disk                                                                      |
| Browser copy     | backend/src/streamscout/api/app.py: download_job_file; frontend/src/App.tsx: downloadMp4 | local HTTP bytes/time separately; browser completion requires browser observation                                                    |

Use monotonic durations and UTC event timestamps. Keep only redacted structured diagnostics, never signed URLs, cookies or raw secret-bearing commands. Report local file growth as file growth, not network speed. Do not fabricate retrieval percent from final file size; encoding may substantially change size.

## Downloader behavior and concurrency

get_section supplies --download-sections and no --force-keyframes-at-cuts. Installed yt-dlp 2026.11.23 routes supported nonempty section bounds through FFmpegFD. Its code inserts input -ss/-t and uses -c copy unless forced keyframes are requested. This first stage is generally retrieval/remux, followed by one application encode; calling it two full encodes would be inaccurate.

The application's analysis path already requests --concurrent-fragments 8. That applies when its selected downloader supports native fragment concurrency. Adding the same flag to the FFmpeg section path is not a justified acceleration: it does not turn FFmpeg retrieval into yt-dlp's native parallel downloader. Confirm selected downloader for each actual format. [Official yt-dlp options](https://github.com/yt-dlp/yt-dlp#download-options)

No application-level full-video fallback exists in get_section, but no byte/range capability guard proves that a remote server honors efficient seeking. Full compressed audio acquisition is intentional; a confirmed combined A/V fallback for analysis is a separate case. For late ranges, compare received payload with the selected interval's rendition bitrate and fragment/keyframe overhead, not with duration alone.

## Ranked strategy

1. **Correctness and telemetry first.** Implement A01–A03 and timed stages. Add source/local PTS mapping and reject short or shifted outputs. A compliant encode remains the fallback. Keep the failed original artifact unchanged.
2. **Avoid repeated work.** Freeze supported exact format IDs and source facts; refresh expiring transport internally with identity checks. Reuse verified acquired units within one accepted job/overlap union. Key reuse by source identity, format, interval/context, timestamp mapping and tool/normalization settings. Bound disk lifetime; do not add a permanent cache.
3. **Conditional native fragment transport.** Only if retrieval dominates and protocol evidence supports it: build a bounded range-selected manifest/fragment plan, including init segments, exact durations, ordering, discontinuities, audio/video alignment and decode context. Route all requests/redirects through validated transport. Refuse encrypted/authenticated/unsupported cases; no access-control bypass or whole-source fallback. Compare concurrency 1, 2 and 4 at identical quality; consider 8 only if prior results show improvement without errors, throttling or reserve pressure. Retain FFmpeg range retrieval for formats whose behavior is proven.
4. **One-pass retrieve/decode/trim/encode experiment.** If scratch I/O or serialized stages dominate, test bounded input seeking plus accurate trimming directly into normalized output. This can overlap retrieval and encoding and avoid compressed scratch readback, but makes retries and A/V timeline recovery harder. Adopt only with controlled seek/context, output validation and cancellation evidence. Never pair forced-keyframe acquisition encoding with the existing second full encode.
5. **CPU encode tuning only after measurement.** Keep dimensions, FPS, audio and quality contract unchanged. Test faster presets on identical retained input with decoded quality metrics and blind spot checks plus size comparison; equal CRF is not proof of equal quality. Cap threads only when host contention/API latency warrants it. GPU encoding is deferred, not the baseline fix.
6. **Stream copy is a gated product change.** SRS 7.2 explicitly specifies normalization. A general -c copy replacement violates it. A future approved fast path would need existing H.264/yuv420p/CFR/SAR/audio compliance, valid decode boundaries and the same duration/sync tolerances. Otherwise encode. Boundary-only “smart rendering” is not an initial task: codec parameters and joins add significant risk.
7. **Make saved-file access obvious.** Export already creates the MP4 in the output directory. Explain that the browser button saves an additional copy, offer the existing output location, and keep native streaming and validated attachment access. Do not re-fetch the platform media.

FFmpeg documents that stream-copy seeking can retain pre-target material whereas accurate seeking during transcoding discards it. Any combined or single-pass strategy must account for source start times and validate content boundaries. [FFmpeg main options](https://ffmpeg.org/ffmpeg.html#Main-options)

## Decide from evidence

- Low receive rate, low encode CPU and long retrieval stage: examine protocol, CDN response/retry behavior and fragment scheduling; general speed-test results are not source-CDN measurements.
- Sustained encode CPU and low FFmpeg media speed after acquisition: encoding dominates; network tuning will not shorten that stage.
- High disk latency/queue length with write/read stalls: compare same-drive versus separate-drive staging, sufficient free space and reduced intermediate I/O.
- Long extraction before first byte: reuse valid resolved facts; do not misdiagnose it as a download stall.
- Long queued interval: show the active job and waiting stage. Preserve one heavy worker; do not overlap independent high-resolution exports speculatively.

Potential benefits are conditional, not numerical promises. If fraction p of total wall time is eliminated, ideal speedup is at most 1/(1-p); measure p before estimating savings. Maintain serial baseline and change one variable at a time.

## Measured follow-up, 25 November 2026

The active app exported a 60-second interval (13,165,000–13,225,000 ms) from Twitch VOD 2938193982 at Best available. yt-dlp selected one 1080p60 `m3u8_native` H.264/AAC format (`1080p60`, reported 6299.048 kb/s). The job succeeded with a 37,134,313-byte MP4. Recorded wall times: queue 0 ms, acquisition 89,234 ms, encoding 64,547 ms, validation 562 ms, total 154,343 ms. Acquisition includes extraction, transfer and source probing; local file growth was observed, but wire bytes were not measured. This single run indicates that both retrieval and encoding matter. It does not identify whether CDN bandwidth, request latency or FFmpeg HLS behavior dominates acquisition, nor predict a 20-minute run.

A 360p diagnostic export of the same interval failed pixel-aspect validation. A separate five-second 360p acquisition had 640×360 video but no sample-aspect tag; the unfiltered encode also lacked the tag. The encoder now writes square-pixel output and pads odd dimensions, with a deterministic local regression fixture. A subsequent live five-second attempt produced no video stream, so a fresh 360p performance comparison is still unmet. Do not treat that failed attempt as a measured quality or throughput result.

CPU encode exploration used three five-second windows from the already encoded 1080p output, rather than the original HLS acquisition. At CRF20/preset fast, encode times were 3.707, 7.200 and 4.588 seconds. At CRF19/preset veryfast they were 2.091, 3.105 and 2.100 seconds, with lower SSIM in every window. At CRF16/preset veryfast, times were 2.043, 4.138 and 2.071 seconds; SSIM was near the fast baseline (slightly lower in two of three windows), with output files about 19–25% larger. These are exploratory second-generation encodes, not proof of equal original-source quality or long-range speed. Keep the current preset until paired original-source quality, storage and boundary checks justify a change.

## Follow-up live 360p check, 25 November 2026

A direct `export_one` run on Twitch VOD 2938193982 for 13,165,000 to 13,170,000 ms succeeded with the updated source. The output was 327,366 bytes and exactly 5.000 seconds: H.264, 640x360, 30 fps, square pixels, and 48 kHz stereo AAC. Acquisition took 45,109 ms, encoding 1,359 ms, validation 328 ms, and total 46,812 ms. This validates the pixel-aspect fix on one live short range. It is not a controlled 1080p versus 360p throughput comparison because the measured ranges differ in length, and acquisition includes extractor and probe time. The running web service has an active analysis job and has not yet loaded this source change.

## App-driven 360p export and download check, 25 November 2026

After the active analysis finished, the local service restarted with its session and four prior jobs preserved. The first 360p retry failed as `WORKER_EXITED`: the temporary session-restore entry point executed during Windows multiprocessing import after its snapshot file had been removed. `.tools/restore_live_session.py` now runs its setup only under `if __name__ == "__main__"`. The service was restarted again with the same session and history. A repeat 60-second 360p export job, `81d6d2c2-0ead-46f6-9868-ca4ea8aee489`, succeeded: 6,999,918-byte MP4, acquisition 16,094 ms, encoding 5,578 ms, validation 281 ms, total 21,953 ms. The native download endpoint returned HTTP 206 for a 1,024-byte range with `video/mp4`, the correct total byte count, and an attachment filename. This proves server-side file access, not completion of a browser save. The 1080p and 360p runs use the same 60-second interval but different quality; their times must not be used as an equal-quality speedup claim. The acquisition timing remains sensitive to CDN conditions and includes extractor/probe work.

## Original-source CPU and acquisition experiments, 26 November 2026

One completed 20:27 YouTube 1080p60 export (`OIeLbmyraRQ`) took 2,388.203 s: acquisition 862.016 s and encoding 1,525.141 s. Its 972,960,412-byte MP4 passed the output checks. The source selected by yt-dlp for the following diagnostic windows was AV1 video plus Opus audio. Three separate eight-second windows at the start, middle and end of the selected range were retrieved once each, then encoded from the **same retained source files** with both CPU profiles. This isolates the encoder comparison from CDN variation. All six MP4s passed `validate_output` and sampled decoding.

| Window | `fast/CRF20` encoding | `faster/CRF18` encoding | Baseline size | Faster size | SSIM to original source, baseline → faster |
| --- | ---: | ---: | ---: | ---: | ---: |
| Start | 28.453 s | 18.969 s | 7,627,547 B | 8,967,646 B | 0.993305 → 0.994123 |
| Middle | 16.031 s | 10.343 s | 4,270,880 B | 5,108,406 B | 0.992658 → 0.993426 |
| End | 34.453 s | 19.641 s | 9,596,061 B | 11,536,692 B | 0.989178 → 0.990422 |

The chosen `faster/CRF18` profile reduced CPU encode wall time by about 33–43% in these short samples and enlarged the output by 18–20%. Higher SSIM on these samples is evidence against a measurable loss by this metric; it is not a full-duration or perceptual quality guarantee. `veryfast/CRF16` was explored but enlarged files by roughly 34–38% and was not adopted. The app now defaults to **Faster CPU** and offers **Smaller MP4** (`fast/CRF20`) as a selectable alternative. Stream normalization remains H.264/yuv420p/CFR and AAC48k stereo. The running app was restarted after its three jobs became terminal; the ready session, one selected section and completed export history were restored.

Acquisition still re-extracts metadata for each export and writes an intermediate compressed section. A **single-pass** yt-dlp/FFmpegFD experiment used `--download-sections`, `--force-keyframes-at-cuts`, a direct normalized MP4 output, and an eight-second output limit. It avoided the intermediate section and second FFmpeg process. The start and middle trials completed in 20.062 s and 17.297 s, compared with 27.234+18.969 s and 26.063+10.343 s for their separate retrieval and encode trials; these were not simultaneous paired network runs. All three single-pass MP4s passed output and sampled-decode checks. Per-frame SSIM against the original source was identical to the two-stage `faster/CRF18` output for each of the three windows (480 frames each). The end-window elapsed time was not retained, so no speed ratio is claimed for it.

**Do not enable single-pass in production yet.** A stdout Matroska attempt began video 3.079 s late. A fragmented MP4 pipe contained 114 extra leading frames (1.9 s) and reported 15 s for a 10 s request. Direct file output corrected those three tested windows, but Twitch/HLS behavior, arbitrary frame rates, source continuity, long-range interruptions, progress reporting, disk reserve, and cancellation have not passed the production gates. A failed one-pass attempt must not silently fall back to downloading the whole source. The current two-stage acquisition remains the reliable default while these gates are tested. A single middle-window H.264 acquisition took 20.094 s versus 26.063 s for AV1, but changed source bitrate/size and network conditions; it is insufficient evidence to change automatic format selection.

## Correctness gate update, 25 November 2026

The first P0-2 implementation increment adds explicit decoded video/audio trim, rational source FPS normalization, and pre-encode rejection of known missing starts/tails. Synthetic continuous-timestamp fixtures passed keyframe-preroll, nonzero-PTS, audio-pulse and rational-FPS cases. This does not prove timestamp alignment on Twitch/YouTube HLS or discontinuous manifests. Before an equal-quality retrieval optimization, measure first/middle/last content on authorized live sources, define an independently checkable source-to-local PTS map, and reject unsupported discontinuities. The current long export is still running; do not restart the service until it reaches a terminal state.

## Bounded retry evidence, 25 November 2026

After a late failed transfer, the previous retry loop discarded the temporary file and started the entire selected range again. The new loop retries a transient failure only if no temporary file growth was observed, and it uses one overall deadline. It reports a safe classified error and states when a partial file cannot resume. This prevents automatic duplicate retrieval of hundreds of megabytes; it does not preserve or resume partial MP4 data. FFmpeg's HLS `seg_max_retry=2` recovered a controlled one-time HTTP 503 segment failure; generic HTTP reconnect alone did not. The HLS option is restricted to inspected all-HLS sources because it failed on direct MP4 input. A five-second public Twitch smoke acquisition succeeded with this route. The original long-transfer cause remains unmeasured because its raw child log was discarded by the old code.

## Long YouTube range diagnosis, 25 November 2026

A 22:04 Best available YouTube export (video `91c96JtcIFg`, 29:15-51:19) fetched approximately 1.49 GB into temporary files but was rejected before encoding because `validate_acquired_span` measured at least one stream more than 250 ms short. That version did not retain the exact stream lengths. The selected formats were separate HTTPS 1440p60 video/audio (`400+251`); a 10-second range from the same start measured 10.000 s video and 10.014 s audio, so short-range behavior did not identify the long-range cause. The new bounded 2-second tail-context request may cover normal end-seek truncation while preserving exact output trim. It has not yet been validated on the failed long range and cannot repair a truly missing source span. Future failures report measured and required stream durations, which will distinguish small end truncation from a large gap.


## Guarded retrieval, 27 November 2026

Retrieval now routes yt-dlp and its FFmpeg section downloader through a short-lived loopback CONNECT proxy that rejects private destinations and caps received bytes. Five-second live YouTube and Twitch exports passed. This closes one network-safety gap but adds a local forwarding step. The runs were not paired under controlled network conditions; do not attribute their times to the proxy or claim acquisition is optimized. A direct single-pass export remains gated by source-time correctness, cancellation, long-range and transport tests. See `OPTIMIZATION_PLAN.md` for the proxy implementation and remaining P0-7 work.
