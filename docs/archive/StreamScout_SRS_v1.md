# StreamScout — Software Requirements Specification

**Document version:** 1.0  
**Status:** Initial build specification  
**Prepared:** 25 November 2026  
**Audience:** Project owner, AI coding agent, and developers  
**Product type:** Local-first web application

---

## 1. Introduction

### 1.1 Purpose

This Software Requirements Specification (SRS) describes the goals, scope, user workflow, functional requirements, quality requirements, proposed architecture, constraints, and implementation plan for **StreamScout**. It is intended to be the primary handoff document for an AI coding agent implementing the first working version.

The agent should treat requirements marked **MUST** as the MVP baseline. Items marked **SHOULD** are important but may be staged after the core workflow works. Items marked **OPEN** require a practical implementation decision or later confirmation; do not silently turn them into permanent product commitments.

### 1.2 Product summary

StreamScout is a locally running web application that accepts a YouTube or Twitch VOD URL, analyzes the source for potentially interesting activity, groups detected moments into longer sections, and lets the user download only the selected sections. The selected sections are intended to be passed into the user's **existing AI clipping software**, which will identify and create the final short clips.

StreamScout is a **source-footage pre-filter**, not an AI clip editor. Its main value is to reduce unnecessary downloading, storage, and the amount of footage sent to the user's separate clipping tool.

### 1.3 Definitions

| Term | Meaning |
|---|---|
| VOD | A recorded video-on-demand stream or video. |
| Candidate section | A longer time range StreamScout recommends for review and possible download. |
| Activity score | A heuristic score estimating how much detectable activity occurs in a section. It is not an AI understanding or quality score. |
| Audio-first analysis | Analyze audio signals first, then inspect selected video frames to add visual evidence. |
| Progressive analysis | Process the source in chunks and show candidate sections before the whole source has finished. |
| Temporary session | An analysis workspace that is not retained as a permanent project history. |

## 2. Goals and success criteria

### 2.1 Primary goals

1. Accept a supported YouTube or Twitch VOD URL.
2. Analyze long videos efficiently without routinely downloading the entire high-quality video.
3. Detect potentially interesting activity using lightweight, non-AI signal analysis.
4. Recommend **larger sections**, generally around 10–30 minutes where the detected activity supports that range, rather than trying to produce final short clips.
5. Show recommendations progressively while analysis continues.
6. Let the user review, adjust, select, and download individual sections or combine selected sections into one MP4.
7. Preserve completed downloads on disk while keeping analysis sessions temporary.

### 2.2 Success criteria

The MVP is successful when a user can paste a supported VOD URL, see its metadata, start an audio-first progressive analysis, review evidence-backed candidate sections, adjust and select ranges, choose an available output quality, and download selected ranges as separate MP4 files or one combined MP4.

The application must be honest about what its detectors can and cannot infer. It must not claim to understand a conversation, identify a joke, or reliably classify laughter without an appropriate model.

### 2.3 Performance ambition

The project aims to make analysis substantially faster and lighter than downloading and processing a full high-quality VOD. An 8-hour VOD analyzed in approximately 10 minutes is an **optimization goal to benchmark**, not a guaranteed service level. Actual time depends on network speed, platform delivery, media seeking behavior, source encoding, sampling settings, and computer performance. The application must display real progress and must not promise a fixed completion time.

## 3. Scope

### 3.1 In scope for the MVP

- Local web UI opened in a desktop browser, with the service running on the user's Windows 11 computer.
- TypeScript frontend; React with Vite is the proposed starting point.
- Python backend; FastAPI is the proposed starting point.
- YouTube and Twitch VOD URL intake.
- Metadata lookup, including title, thumbnail when available, duration, and available formats/resolutions.
- Hybrid media handling: audio-only or low-bitrate audio access for initial analysis; selected-frame inspection for visual evidence; source-range retrieval only when needed for previews or selected downloads.
- Audio-first, chunk-based, progressive analysis.
- Non-AI indicators: loudness/energy changes, sudden volume peaks, speech activity estimation, and acoustic patterns that may correlate with laughter or excitement.
- Lightweight visual scene-change estimation from sampled frames.
- Automatic grouping of nearby activity into longer candidate sections.
- Manual adjustment of candidate start and end times.
- Recommendation evidence, timestamps, duration, activity score, and preview affordance.
- User-selectable output quality, limited to formats available from the source.
- Separate MP4 downloads and a single combined MP4 download.
- Temporary analysis sessions; downloaded output files persist.

### 3.2 Out of scope for the MVP

- Creating or editing final short-form clips.
- Replacing the user's existing AI clipping software.
- Local AI models, local LLMs, Whisper, or other local speech-recognition models.
- Paid AI APIs or cloud AI inference.
- Semantic understanding of dialogue, jokes, game events, story context, or topic relevance.
- Automatic captions, transcription, title generation, face recognition, or speaker identification.
- Other source platforms such as Kick, Facebook, or local uploaded files unless added in a later release.
- Permanent project library, cloud sync, user accounts, multi-user collaboration, or remote hosting.
- Circumventing DRM, paywalls, access controls, authentication restrictions, or platform restrictions.

### 3.3 Target user and usage environment

The MVP is designed for one user operating StreamScout locally on a Windows 11 laptop. The currently discussed test environment is approximately 16 GB RAM, an Intel Core i5 processor, and an NVIDIA GPU; the exact CPU generation, GPU model, and VRAM are not yet specified. The design must not require the GPU or assume a particular NVIDIA feature. CPU-based operation should remain possible.

The browser communicates with a backend on the same machine, normally through a localhost address. The service must not be exposed to the public network by default.

## 4. User workflow

1. **Start a session.** The user opens StreamScout in a browser.
2. **Provide a source.** The user pastes a YouTube or Twitch VOD URL.
3. **Validate and inspect.** StreamScout validates the supported URL and retrieves metadata and available formats. It displays the title, thumbnail if available, duration, and source availability.
4. **Choose analysis behavior.** The user may use recommended automatic settings or customize sensitivity, detection preferences, and visual sampling frequency. Recommended defaults should be available so the user does not have to tune every option.
5. **Analyze progressively.** StreamScout obtains audio in manageable chunks, runs lightweight audio analysis, and inspects selected video frames for additional visual evidence. It reports progress and publishes promising candidate sections as they are found.
6. **Review recommendations.** Each candidate shows start/end time, duration, activity score, reason(s) for selection, interesting timestamps, and a preview when technically available.
7. **Adjust sections.** The user can change candidate start and end times. The interface should also make it possible to remove a candidate and select which candidates to download. Merging/splitting recommendations is a useful extension if it can be implemented cleanly.
8. **Choose output.** The user selects one of the available qualities: 360p, 480p, 720p, 1080p, or best available. Only qualities actually offered by the source may be displayed.
9. **Download.** The user chooses separate MP4 files, one combined MP4, or both. Only selected ranges are retrieved for output.
10. **Finish or start again.** Completed downloads remain on disk. Analysis data and temporary working files are cleared when the user starts a new session, with a warning before clearing an unfinished session.

## 5. Functional requirements

Priority definitions: **MUST** = required for MVP; **SHOULD** = strongly preferred; **COULD** = optional enhancement.

### FR-01 — Source URL input (MUST)

The system shall accept a YouTube or Twitch VOD URL and reject unsupported or malformed URLs with a clear message. Initial support should target publicly accessible VODs that the media retrieval tool can access without bypassing restrictions.

### FR-02 — Source metadata (MUST)

The system shall retrieve and display available source metadata: title, duration, thumbnail when provided, platform, and available video/audio formats or resolution choices. Missing metadata must not crash the workflow.

### FR-03 — Analysis settings (MUST)

The system shall provide automatic recommended settings and allow user customization. At minimum, settings should cover detection sensitivity, enabled detection signals, visual sampling frequency, and analysis speed/detail. A user should be able to start with defaults without configuring each field.

### FR-04 — Progressive chunk processing (MUST)

The system shall divide analysis into manageable chunks and publish progress as chunks are processed. Candidate sections found in completed chunks should become visible before the full source analysis finishes. The UI shall distinguish queued, processing, completed, and failed states.

### FR-05 — Audio-first signal analysis (MUST)

The system shall analyze source audio before or ahead of detailed visual inspection. It should calculate lightweight features such as RMS/energy, loudness changes, transient peaks, and other signal changes to identify activity windows.

### FR-06 — Speech activity estimation (SHOULD)

The system should estimate whether speech is present using a non-AI voice activity detection approach or signal-based heuristic. It shall not transcribe speech or claim to understand spoken content.

### FR-07 — Laughter and excitement proxies (SHOULD)

The system should expose acoustic patterns that may correlate with laughter or excitement, using non-AI signal features such as energy, pitch/tonality changes, and rhythmic variation where feasible. These are **probabilistic proxies**, not reliable semantic classifications. The UI and documentation must avoid claiming that laughter or excitement has been definitively identified.

### FR-08 — Visual inspection and scene-change evidence (MUST)

The system shall inspect selected video frames after audio analysis identifies candidate windows. It should use lightweight image/frame comparison to estimate visual changes, rather than a vision AI model. Visual sampling frequency must be configurable. If visual access is unavailable or too expensive, audio-based recommendations must still be usable and the UI must indicate that visual evidence is unavailable.

### FR-09 — Candidate grouping (MUST)

The system shall group nearby activity windows into longer candidate sections. Grouping should be automatic and configurable through recommended/default settings. A 10–30 minute section is a typical target, not a rigid rule: the system should not pad a candidate with uninteresting time solely to hit a duration target.

### FR-10 — Recommendation details (MUST)

Each recommendation shall show:
- Start timestamp and end timestamp.
- Total section duration.
- Heuristic activity score.
- Reasons/evidence that caused the recommendation, such as audio peak, speech activity, acoustic excitement proxy, or visual change.
- Interesting activity timestamps inside the section.
- A video preview affordance when the source platform and retrieval method make it feasible.

The activity score shall be presented as a heuristic indicator, not an objectively validated measure of entertainment or clip quality.

### FR-11 — Manual section adjustment (MUST)

The user shall be able to edit a recommendation's start and end timestamps before downloading. The system shall validate that the start is earlier than the end and that both timestamps fall within the source duration. The user should be able to remove recommendations and select/deselect them.

### FR-12 — Preview (SHOULD)

The UI should allow the user to preview the recommended source range or a representative excerpt. Preview implementation may use the source player or a temporary low-quality/local preview, depending on platform capabilities. Preview must not silently download the full source video.

### FR-13 — Output quality selection (MUST)

Before downloading, the user shall choose a quality option from those actually available for the source. The target choices are 360p, 480p, 720p, 1080p, and best available. Unsupported qualities must be hidden or disabled and clearly identified.

### FR-14 — Download selected ranges (MUST)

The system shall retrieve only the user-selected time ranges for output, rather than downloading the entire high-quality source by default. It shall use a platform-compatible partial retrieval strategy where supported. If the platform or format forces extra segment retrieval around a cut boundary, the system should minimize excess transfer and report failures clearly.

### FR-15 — Separate and combined outputs (MUST)

The user shall be able to download selected ranges as separate MP4 files, as one combined MP4, or both. The combined file shall place selected ranges in the order chosen or source-time order; source-time order is the proposed default. If accurate concatenation requires re-encoding, the backend may re-encode the affected output and should communicate that this may take longer.

### FR-16 — Download persistence (MUST)

Completed output files shall remain on disk after the analysis session ends or a new session begins. The application should provide a clear output location and open/reveal-folder affordance if supported by the local environment.

### FR-17 — Temporary sessions (MUST)

Analysis results, progress state, and temporary media cache shall be treated as session data, not as a permanent project library. Starting a new session shall clear the previous session's analysis state and temporary files after asking for confirmation when work is unfinished. Completed downloads must not be deleted as part of session cleanup.

### FR-18 — Errors and recovery (MUST)

The system shall display actionable errors for unsupported URLs, unavailable/deleted/private VODs, network failures, rate limiting, missing formats, partial download failures, and FFmpeg/tool errors. An error in one chunk should not corrupt already completed recommendations. Where practical, analysis should be able to continue from the next chunk or allow retry.

### FR-19 — Local-only operation (MUST)

The MVP shall run locally on the user's computer and shall not require a hosted backend. It shall not upload source media or analysis results to a third-party AI service.

## 6. Non-functional requirements

### NFR-01 — Performance

The application should be efficient enough to make long-VOD pre-filtering practical. It must process audio in chunks and avoid downloading full-resolution video solely for initial analysis. The project should benchmark representative 1-hour and 8-hour sources. The approximate 10-minute analysis of an 8-hour video is an aspirational benchmark, not a guaranteed requirement.

### NFR-02 — Resource usage

The system should be usable on the discussed 16 GB RAM laptop environment. It should avoid loading an entire VOD or its decoded audio/video into memory. Chunk sizes, frame sampling, and parallelism should be configurable or conservatively bounded. GPU acceleration must be optional.

### NFR-03 — Usability

The primary workflow should be understandable without technical knowledge. Defaults should work for a first-time user. Progress, estimated remaining work (only when a meaningful estimate exists), recommendation evidence, quality availability, and output location should be visible.

### NFR-04 — Reliability

Long-running analysis and downloads must not block the web UI. Failures should be reported per source, chunk, or download task. Temporary files must be cleaned up safely without deleting completed user downloads.

### NFR-05 — Privacy

Source media, temporary audio, frame samples, analysis results, and downloads should remain on the local computer. No analytics or telemetry should be added by default. The backend should bind to localhost unless the user explicitly changes the deployment model in a future version.

### NFR-06 — Maintainability

The frontend, API layer, source retrieval, analysis pipeline, recommendation grouping, and download pipeline should be separated into clear modules. External tools must be invoked with safe argument handling and meaningful logs.

### NFR-07 — Compatibility

The initial supported operating system is Windows 11. Use cross-platform libraries where practical, but Windows 11 behavior is the MVP test target. Document required FFmpeg and Python installation/configuration.

### NFR-08 — Truthful output

The app must distinguish measured signals from inferred interpretations. It must not advertise the activity score as an AI score, guarantee interesting content, or promise that every laugh, exciting moment, or important event will be detected.

## 7. Proposed technical architecture

This is a proposed implementation baseline based on the project decisions. The coding agent may adjust package choices when compatibility testing justifies it, but must preserve the product constraints: TypeScript frontend, local Python backend, no local AI models, no paid AI APIs, and local media processing.

### 7.1 Proposed stack

| Layer | Proposed technology | Responsibility |
|---|---|---|
| Frontend | React + TypeScript + Vite | Local browser UI, settings, progress, candidate review, download selection. |
| Backend API | Python + FastAPI | Session API, validation, job lifecycle, progress/events, file access. |
| Source metadata/media | yt-dlp | Platform metadata and source format discovery; partial retrieval where supported. |
| Media processing | FFmpeg / ffprobe | Audio extraction/decoding, frame extraction, cutting, remuxing, concatenation. |
| Audio analysis | NumPy/SciPy and lightweight signal features; optional non-AI VAD library | Loudness, RMS, peaks, speech activity estimates, acoustic proxies. |
| Visual analysis | OpenCV and/or PySceneDetect | Frame sampling and lightweight visual-change estimation. |
| Job progress | FastAPI background worker with Server-Sent Events (SSE) or WebSocket | Progressive progress and candidate updates. |
| Session storage | In-memory session state plus per-session temporary folders | Temporary MVP state; no permanent project history. |
| Output storage | Local filesystem | Persistent downloaded MP4 files. |

### 7.2 Processing pipeline

1. Validate URL and inspect metadata/formats.
2. Create a temporary session and analysis job.
3. Select a conservative chunk size and audio source/format.
4. Retrieve or stream audio chunks without downloading full-quality video.
5. Extract signal features and identify audio candidate windows.
6. Inspect selected video frames around candidate windows and, where practical, perform sparse visual-change sampling.
7. Combine evidence into a tunable heuristic activity score.
8. Merge nearby activity windows into longer candidate sections.
9. Publish newly completed recommendations and progress to the frontend.
10. On user request, retrieve the selected source ranges at the chosen quality, cut/remux/re-encode as needed, and save MP4 output.
11. Clean temporary analysis files at session end or when a new session is started; preserve completed downloads.

### 7.3 Key design rule: avoid full-source video download

The normal analysis path must not download the full high-quality source video. It should use audio-only or low-bitrate audio access for audio analysis, inspect only selected or sparsely sampled frames for visual evidence, and retrieve the selected video ranges when the user chooses to download them.

This is an optimization strategy, not a guarantee that the platform will transfer only exact requested bytes. Some delivery formats use fragments or require seeking/adjacent fragment retrieval. Measure real transfer behavior for both YouTube and Twitch before claiming exact bandwidth savings.

### 7.4 Progressive updates

The API should expose current job state and incremental candidate updates. SSE is a reasonable first choice for one-way progress updates from backend to frontend; WebSockets are also acceptable if the implementation needs two-way real-time messaging. Avoid adding a message broker or separate worker service in the first MVP unless tests show it is required.

## 8. Suggested API contract

The following endpoints are a starting contract, not a requirement to keep these exact names. Keep the API consistent and document any changes.

| Method and route | Purpose |
|---|---|
| `POST /api/sessions` | Create a temporary session for a source URL; validate and return metadata. |
| `GET /api/sessions/{session_id}` | Return source metadata and session/job state. |
| `POST /api/sessions/{session_id}/analysis` | Start analysis with automatic defaults or user settings. |
| `GET /api/sessions/{session_id}/events` | SSE stream for progress, chunk completion, and new recommendations. |
| `GET /api/sessions/{session_id}/sections` | Return current candidate sections and evidence. |
| `PATCH /api/sessions/{session_id}/sections/{section_id}` | Update a section's start/end time or selection state. |
| `POST /api/sessions/{session_id}/downloads` | Create separate and/or combined output jobs for selected ranges and chosen quality. |
| `GET /api/downloads/{download_id}` | Return download job status and output details. |
| `DELETE /api/sessions/{session_id}` | Clear session analysis state and temporary data, preserving completed downloads. |

The API must validate IDs, timestamps, output paths, and requested formats on the backend. Do not trust browser-supplied file paths.

## 9. Suggested data model

### Session

- `session_id`
- `source_url`
- `platform`
- `title`
- `thumbnail_url` (optional)
- `duration_seconds`
- `available_formats` / `available_resolutions`
- `session_status`
- `analysis_job_id` (optional)
- `created_at`

### Analysis settings

- `mode`: recommended automatic or custom
- `analysis_speed`: fast, balanced, or thorough
- `enabled_signals`: audio peaks, speech activity, acoustic excitement/laughter proxy, visual changes
- `audio_sensitivity`
- `speech_sensitivity` (if supported by the chosen detector)
- `visual_sampling_frequency`
- `grouping_sensitivity` or equivalent gap/merge settings

The default speed preference selected during discovery is **balanced**: aim for practical processing time while still trying to catch most potentially interesting sections.

### Candidate section

- `section_id`
- `start_seconds`
- `end_seconds`
- `duration_seconds`
- `activity_score`
- `evidence_items[]` (signal type, timestamp/range, measured value or short explanation)
- `selected_for_download`
- `preview_status` / preview reference (optional)
- `status`: provisional, ready, adjusted, or unavailable

### Download job

- `download_id`
- `session_id`
- `selected_section_ids[]` or validated time ranges
- `quality_requested`
- `output_mode`: separate, combined, or both
- `job_status`
- `progress`
- `output_files[]`
- `error_message` (optional)

## 10. Interface requirements

The MVP should have a simple, responsive desktop layout with these views or panels:

1. **Source panel:** URL input, inspect button, source title, thumbnail, duration, and available quality information.
2. **Analysis settings panel:** recommended automatic mode and a custom settings area. Settings should remain understandable and avoid exposing unnecessary signal-processing jargon.
3. **Analysis progress panel:** current stage, percent or chunk progress where meaningful, elapsed time, and live updates.
4. **Recommendations list:** one card/row per candidate with time range, duration, score, reasons, internal activity timestamps, preview, and select control.
5. **Section adjustment:** editable start/end timestamps with validation.
6. **Download panel:** quality selector, separate/combined/both output choice, download status, and output folder information.
7. **Session reset:** start-new-session action with confirmation when current work is unfinished.

## 11. Analysis and scoring guidance

### 11.1 Signal categories

- **Loudness / energy:** RMS or loudness rise, high-energy windows, sudden increases, and changes relative to a local baseline.
- **Speech activity:** non-AI speech-presence estimation; no transcription.
- **Acoustic excitement / laughter proxy:** combinations of energy, pitch/tonality variation, and rhythmic features. Treat as weak evidence, not a label with certainty.
- **Visual change:** difference between sampled frames, histogram/feature changes, or a lightweight scene-change detector.

### 11.2 Activity score

Use a transparent, tunable heuristic score. Normalize individual feature values before combining them. Keep the component evidence available so the user can see why a section was recommended. Initial weights should be treated as calibration parameters, not scientifically validated constants. Avoid a single opaque score that gives no explanation.

### 11.3 Grouping

Convert feature peaks into timestamped activity windows, then merge nearby windows using configurable gap/merge logic. Extend boundaries enough to preserve context. Do not force every recommendation into exactly 10–30 minutes; duration depends on the source's activity pattern. Allow the user to adjust boundaries manually.

## 12. Error handling and edge cases

The implementation should explicitly handle:

- Unsupported URL or non-VOD/live URL.
- VOD deleted, private, region-restricted, age-restricted, or otherwise inaccessible.
- Platform rate limiting, transient network failure, or expired media URLs.
- Source with no usable audio track.
- Source with no available requested resolution.
- Video and audio delivered in separate formats that require muxing.
- Inexact seek boundaries or fragment-based downloads.
- Candidate start/end values outside the source duration.
- Overlapping, duplicate, or adjacent candidate ranges.
- Corrupted or missing temporary chunk.
- FFmpeg or yt-dlp missing from PATH or failing.
- User starting a new session during analysis or download.
- Insufficient disk space or failed output write.

Never delete completed downloads during session cleanup. Never attempt to defeat access controls or DRM.

## 13. Security and privacy requirements

- Bind the local API to `127.0.0.1` / localhost by default.
- Accept only supported platform URLs and validate/normalize them before invoking media tools.
- Avoid shell-string command construction; call external processes with argument arrays and safe quoting.
- Do not let the browser request arbitrary local file paths.
- Restrict download output to a configured application output directory unless the user explicitly selects another folder through a safe mechanism.
- Clean temporary files by session-specific directory; avoid broad recursive deletion.
- Do not transmit media, frames, or analysis data to third-party AI services.
- Do not store cookies, credentials, or authentication tokens in logs. Authenticated/private VOD support is not part of the MVP.

## 14. MVP implementation phases

### Phase 1 — Foundation

- Create React + TypeScript + Vite frontend and FastAPI backend.
- Add local run instructions and health-check route.
- Add URL validation and metadata lookup for YouTube/Twitch.
- Display metadata and available source formats.

**Exit condition:** a supported URL can be inspected and the UI receives accurate metadata or a clear error.

### Phase 2 — Audio analysis prototype

- Verify FFmpeg and yt-dlp availability.
- Access audio without downloading the full high-quality video.
- Process audio in chunks.
- Calculate energy/loudness features and detect activity windows.
- Add basic speech activity estimation without AI models.

**Exit condition:** a sample VOD produces timestamped audio activity windows, with memory use bounded by chunk processing.

### Phase 3 — Progressive analysis and visual evidence

- Implement long-running job state and SSE/WebSocket progress.
- Publish partial results per chunk.
- Inspect selected frames and estimate visual changes.
- Add transparent evidence and initial activity scoring.

**Exit condition:** recommendations appear while analysis continues and show their supporting evidence.

### Phase 4 — Grouping and review UI

- Group activity windows into longer sections.
- Implement editable boundaries and selection/removal.
- Add preview where technically feasible.
- Add automatic defaults and custom settings.

**Exit condition:** the user can review and adjust candidate ranges without restarting analysis.

### Phase 5 — Partial downloads and export

- Retrieve selected ranges at the chosen available quality.
- Produce separate MP4 outputs.
- Produce one combined MP4 from selected ranges.
- Handle muxing, boundary accuracy, failures, and persistent output storage.

**Exit condition:** the user can download selected sections in both output modes and files remain after session reset.

### Phase 6 — Benchmarking and hardening

- Test multiple YouTube and Twitch VODs, including long sources.
- Measure network bytes, analysis time, memory use, CPU/GPU use, and download accuracy.
- Tune chunk size, sampling rate, and grouping defaults.
- Verify cleanup, session reset, and error handling.

**Exit condition:** a documented benchmark report and a stable end-to-end MVP workflow.

## 15. Acceptance test checklist

- [ ] A valid public YouTube VOD URL can be inspected.
- [ ] A valid public Twitch VOD URL can be inspected.
- [ ] Unsupported and inaccessible URLs show clear errors.
- [ ] Metadata includes title and duration, with thumbnail/formats when available.
- [ ] Automatic analysis settings work without user tuning.
- [ ] Custom detection settings can be changed and applied.
- [ ] Analysis processes chunks rather than loading a full source into memory.
- [ ] Progress updates while analysis is running.
- [ ] Candidate sections appear before the entire source finishes.
- [ ] Recommendations show timestamps, duration, activity score, evidence, and internal activity times.
- [ ] The user can change a section's start/end and invalid ranges are rejected.
- [ ] Visual evidence is shown when available; the system still works when it is unavailable.
- [ ] The quality selector lists only qualities available for the source.
- [ ] Selected ranges can be saved as separate MP4 files.
- [ ] Selected ranges can be combined into one MP4 file.
- [ ] Completed downloads remain after a new session starts.
- [ ] A new session clears temporary analysis state only after appropriate confirmation.
- [ ] Temporary media files are cleaned up safely.
- [ ] The backend is local-only by default and no AI API is required.
- [ ] An 8-hour source benchmark records actual analysis time and transfer volume without promising a fixed 10-minute result.

## 16. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Platform changes or rate limits | Metadata, seeking, or downloads may fail. | Isolate source retrieval behind an adapter; pin/test dependencies; provide actionable errors. |
| Partial-range retrieval may fetch extra fragments | Savings may be lower than expected. | Measure actual transferred bytes; use audio-only/low-bitrate analysis; retrieve only selected video ranges. |
| Audio heuristics miss interesting quiet moments | Recommendations may be incomplete. | Allow sensitivity and sampling customization; communicate that results are suggestions. |
| Laughter/excitement cannot be reliably classified without AI | Misleading labels or false positives. | Use cautious “acoustic activity”/“possible laughter-like pattern” wording and expose evidence. |
| Sparse visual sampling misses scene changes | Weaker visual evidence. | Make sampling frequency configurable and benchmark the trade-off. |
| Exact cuts vary by source format | Boundaries may be slightly inaccurate or require re-encoding. | Verify output timestamps; use FFmpeg re-encoding when precision requires it. |
| Long jobs consume resources | UI stalls or system becomes slow. | Chunked processing, bounded queues, conservative concurrency, cancellation/retry design. |
| Download/session cleanup deletes user output | Data loss. | Store downloads separately from temporary session folders and test cleanup thoroughly. |

## 17. Open decisions and implementation assumptions

These details were not fully finalized during product discovery. The agent should choose conservative defaults, document the choice, and avoid blocking the first prototype unless the decision materially changes architecture.

1. **Exact hardware:** obtain the CPU generation, NVIDIA GPU model, and VRAM before any GPU optimization. CPU-only operation remains the baseline.
2. **Supported access model:** MVP assumes publicly accessible VODs without authentication. Do not implement private/account-based access unless explicitly requested later.
3. **Chunk length and concurrency:** benchmark several chunk sizes and use safe defaults; expose advanced tuning only if needed.
4. **Scoring weights:** start with transparent heuristic weights and calibrate using sample streams. Do not present them as scientifically validated.
5. **Preview method:** decide whether source-player preview or temporary local preview is more reliable for each platform. Preview must not fetch the full high-quality VOD.
6. **Output folder:** use a clear default downloads folder and make the location easy to find. A folder picker may be added if reliable in the local browser/app environment.
7. **Merging/splitting recommendations:** required manual boundary editing is confirmed; direct merge/split controls are a useful enhancement but were not explicitly finalized.
8. **Job cancellation:** recommended for usability, especially for long analysis/downloads, but exact cancellation and cleanup behavior should be specified during implementation.
9. **Concurrent sessions:** MVP may support one active analysis session at a time. Do not add complex multi-session management unless required.

## 18. Instructions for the AI coding agent

Build StreamScout incrementally using this SRS as the product contract.

1. Start by creating the frontend/backend skeleton and a short `README` with Windows 11 setup and run commands.
2. Before implementing the full pipeline, prove that yt-dlp and FFmpeg can inspect a sample YouTube VOD and a sample Twitch VOD in the target environment.
3. Implement the smallest end-to-end vertical slice first: URL → metadata → audio chunk analysis → candidate timestamps → selected range download.
4. Keep source retrieval, audio analysis, visual analysis, grouping, and download/export in separate backend modules so platform/tool changes do not require a rewrite.
5. Use TypeScript on the frontend and Python on the backend. Do not substitute Streamlit for the frontend.
6. Do not add local AI models, Whisper, cloud AI APIs, paid APIs, or a hosted backend.
7. Do not download the full high-quality source video as the default analysis method.
8. Do not build final short-clip editing features; StreamScout outputs longer source sections for another clipping tool.
9. Make progress incremental and visible. Avoid blocking API requests for long-running work.
10. Add tests for timestamp arithmetic, grouping, URL validation, session cleanup, and download selection before adding visual polish.
11. Record real benchmark measurements for long sources. Treat the 8-hour-in-10-minute target as an experiment, not a promise.
12. When a requirement cannot be implemented reliably because of platform limitations, explain the limitation and implement the best safe fallback rather than pretending it works.

### Suggested first development milestone

Deliver a working local prototype that can accept a public YouTube or Twitch VOD URL, retrieve metadata, obtain audio without downloading the full high-quality video, analyze the audio in chunks, and show timestamped activity windows with progressive progress. Do not begin with advanced visual styling or a complex settings system; prove the media pipeline first.

---

**End of SRS**
