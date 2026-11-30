# StreamScout SRS review and revision record

**Reviewed:** 25 November 2026  
**Input:** [SRS v1.0, preserved unchanged](docs/archive/StreamScout_SRS_v1.md)  
**Result:** [Finalized SRS v2.0](StreamScout_SRS.md)

## Assessment

The original product is technically plausible as a local, signal-based footage pre-filter. Its strongest decisions were the narrow downstream role, CPU-compatible processing, progressive analysis, honest heuristic labels, and separation of completed downloads from temporary sessions.

Version 1 was not yet an implementation contract. It mixed mandatory and optional behavior, left important lifecycle and media decisions open, and supplied an acceptance checklist without measurable cut/resource/recovery criteria. The largest feasibility risk is platform access and efficient remote seeking, not audio arithmetic. Actual usefulness of acoustic heuristics and the eight-hour/ten-minute target remain unverified.

This review covered all 18 original sections, all 19 functional requirements, all 8 non-functional requirements, the workflow, API/data model, delivery phases, acceptance checklist, risk table, and nine open decisions. Repository inspection found the SRS but no implementation to execute or benchmark. Current primary tool documentation was consulted; no live VOD downloads or performance tests were performed. Source citations supporting tool-specific conclusions are embedded in v2.0 and below.

## Missing details and contradictions

| Finding | Priority | Original gap or conflict | Resolution in v2.0 |
|---|---|---|---|
| R-01 | Critical | FR-14 promises only selected ranges while other sections acknowledge platform/fragment limitations without defining a failure policy. | Define partial retrieval with unavoidable overhead, capability probes, and refusal of unsupported seeking. Full-source export is allowed only when deliberately selected. Sections 3/7; AT-02. |
| R-02 | Critical | Public YouTube/Twitch support is assumed from yt-dlp availability; runtime/token restrictions and efficient late seeking are not proven. | Move platform feasibility to Phase 0. Add YouTube runtime/EJS checks and explicit unsupported-access behavior. Passing metadata is not passing retrieval. Sections 3/12. |
| R-03 | High | “Audio-only” is assumed available; the costs/permission for a muxed fallback are undefined. | Prefer audio-only; disclose and confirm low-resolution combined A/V analysis, or stop if no acceptable rendition exists. Full audio coverage may transfer the whole compressed audio stream. Section 3.2. |
| R-04 | High | FR-06/07 are SHOULD but speech/laughter-like processing appears in MVP scope and phases; “non-AI VAD” is not a specific algorithm. | Explicitly defer both detectors. Retain measurable energy/rise/transient features. Any future learned/statistical VAD needs an explicit fit assessment against the no-model constraint. |
| R-05 | High | FR-08 can suggest visual scene discovery, but the described pipeline looks only near audio candidates. Sparse-frame bandwidth savings are assumed. | Define visual enrichment rather than whole-source discovery; add window/time/payload limits and degraded evidence status. Audio scores do not depend on visuals. Section 6.3. |
| R-06 | High | Progressive grouping can merge across chunks and change timestamps after the user selects/edits them. No ownership or stable-ID rule exists. | Stable candidates, explicit supersession, look-ahead finalization, locked user snapshots, revision checks, and immutable export plans. Sections 6.4/10. |
| R-07 | High | Scores, normalization, weights, thresholds, grouping gaps and context remain unspecified, making tests subjective. | Provide a versioned deterministic baseline, bounded presets, evidence units, gap handling, split rules, and fixture tests. Values are engineering defaults awaiting calibration. Section 6. |
| R-08 | High | 10–30-minute “typical” sections have no maximum/gap behavior; blindly extending them could defeat footage reduction. | Keep no minimum; cap automatic candidates at 30 minutes, split deterministically, and permit manual longer ranges. No padding solely to hit ten minutes. |
| R-09 | High | MP4 describes a container, not codec compatibility; remuxing cannot guarantee exact cuts, and arbitrary clips may not concatenate correctly. | Normalize to a common SDR H.264/AAC output, rational frame rate and dimensions; specify source-time mapping, cut/duration/sync tolerances, and decoded-content validation. Section 7.2. |
| R-10 | High | Separate/combined/both modes leave ordering, overlaps, duplicate footage, and partial failure ambiguous. | Source-time order; preserve separate ranges, union combined ranges, show both semantics in the plan; no silently shortened combined file. Sections 7.1/7.4. |
| R-11 | High | Cancellation appears only as an open decision, although long media jobs and reset require it. | Promote cancellation, process-tree termination, bounded queue/retry and reset sequencing to MUST. FR-20; sections 8/9. |
| R-12 | High | “Temporary” does not distinguish browser refresh, tab closure, backend restart, crashes, and persistent output. | Keep state through browser refresh; continue on tab close; no restart-resume; use ownership manifests, safe orphan cleanup, and persistent export sidecars. Sections 7–10. |
| R-13 | High | Generic FastAPI background work leaves CPU blocking, concurrency, state ownership and shutdown unspecified. | Single API plus supervised worker, bounded messages and job queue; one heavy job at a time, with no distributed infrastructure. Section 8. |
| R-14 | High | Localhost is treated as the principal security control. Malicious websites, host rebinding, arbitrary tool inputs and unsafe path cleanup are not fully addressed. | Add startup token, Host/Origin checks, same-origin serving, constrained adapters/transports, subprocess isolation, root containment and reparse-point checks. Section 11. |
| R-15 | Medium | Fixed listed resolutions and “best available” conflict with real/nonstandard source formats and codec limitations. | Enumerate actual supported SDR heights; deterministic Best resolution and rendition; no silent downgrade/upscale. Section 7.1. |
| R-16 | Medium | Preview is both an expected recommendation affordance and an optional platform-dependent player. | Require a timestamped external link. Defer embedded/local previews, which would introduce player constraints and extra media work. FR-12. |
| R-17 | Medium | No-audio, silence, unknown duration, live archives, changed/expired sources and no-candidate results lack defined outcomes. | Add capability-specific behavior, manual ranges, coverage gaps, finite-duration requirement, and revalidation. Sections 3/9. |
| R-18 | Medium | API lacks cancel, reconnect, manual ranges, planning, output access, idempotency and revision handling. | Specify those routes and schemas, SSE replay/snapshot recovery, typed errors, and bounded retention. Section 10. |
| R-19 | Medium | No concrete output root, filename rules, free-space reserve, publication protocol, or crash behavior. | Known-folder default, separated roots, collision-safe filenames, per-job capacity checks, atomic media publication and recoverable sidecars. Section 7.3. |
| R-20 | Medium | Non-functional language is qualitative; 10-minute aspiration could become an implied promise. | Keep it explicitly non-gating; add measured API/cancel/memory/storage criteria and a release benchmark protocol. Sections 11/13. |
| R-21 | Medium | “Local media remains local” could be read as offline or zero third-party contact. | Distinguish local processing/no AI uploads from unavoidable source/CDN requests and user-opened external source playback. NFR-05. |

“Critical” means an incorrect assumption can invalidate the central product promise; “High” affects correctness, safety, or architecture; “Medium” is necessary to make implementation and acceptance unambiguous. These are specification findings, not observed software defects.

## Technical feasibility findings

| Area | Assessment | Evidence and practical limit |
|---|---|---|
| Metadata and selected ranges | Feasible conditionally | yt-dlp documents range downloads requiring FFmpeg. Each platform/protocol still needs an actual late-range smoke test. [yt-dlp documentation](https://github.com/yt-dlp/yt-dlp#usage-and-options) |
| YouTube setup | Additional dependencies and access uncertainty | EJS and a supported JavaScript runtime must be accounted for. Some clients require PO tokens; anonymous availability cannot be guaranteed from a public URL alone. [EJS guide](https://github.com/yt-dlp/yt-dlp/wiki/EJS), [PO Token guide](https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide) |
| Continuous lightweight audio analysis | Technically straightforward; relevance unproven | Bounded PCM decoding and numerical features fit the proposed CPU architecture. Detecting acoustic variation is feasible; recognizing entertainment, speech meaning or laughter is not established by those features. This is engineering assessment, not a benchmark result. |
| Eight hours in ten minutes | Possible optimization ambition, unverified | Requires 48× throughput. Network transfer, platform throttling, seeking and optional visuals can dominate. A complete compressed audio pass still has a nonzero bandwidth floor. |
| Sparse visual evidence | Feasible with strict budgets | Decoding selected low-resolution windows supports frame comparisons. A small number of sampled frames does not prove small network transfer; dependent frames/fragments and remote seek behavior matter. |
| Exact MP4 cuts | Feasible through decoding/encoding | FFmpeg documents seek-point behavior and different treatment of lead-in frames for transcoding versus stream copy. Boundary and A/V sync tests are mandatory. [FFmpeg documentation](https://ffmpeg.org/ffmpeg.html#Main-options) |
| Combined exports | Feasible with normalization | Concat requires compatible streams/time bases. Normalize selected pieces and validate decoded joins. [FFmpeg concat](https://ffmpeg.org/ffmpeg-formats.html#concat) |
| Responsive local API | Feasible with explicit worker supervision | FastAPI distinguishes small background tasks from heavier computation. A local worker process is sufficient for this single-user scope; no broker is justified yet. [FastAPI documentation](https://fastapi.tiangolo.com/tutorial/background-tasks/#caveat) |
| Downstream clipping compatibility | Generic format is specified; product compatibility unverified | The existing clipping application's name and import constraints were not supplied. Validate its importer later rather than inventing a product-specific claim. |

## Complete requirement disposition

### Original functional requirements

| v1 ID | Disposition | v2 clarification / verification |
|---|---|---|
| FR-01 | Retained, tightened | Exact supported URL/access/duration rules; AT-01. |
| FR-02 | Retained, expanded | Async inspection, required versus optional metadata, media capabilities; AT-01/02. |
| FR-03 | Retained, made concrete | Bounded presets and custom controls, immutable run settings; AT-04. |
| FR-04 | Retained, expanded | Chunk ownership, successful versus attempted coverage, stable progressive updates; AT-03/05/14. |
| FR-05 | Retained, specified | Deterministic audio measurements/score, no semantic claims; AT-03. |
| FR-06 | Explicitly deferred | Optional v1 speech-presence work removed from MVP phases and UI. |
| FR-07 | Explicitly deferred | Optional v1 laughter/excitement proxies removed from MVP phases and UI. |
| FR-08 | Retained, bounded | Visual evidence remains required when enabled/available, with graceful degradation; AT-06. |
| FR-09 | Retained, specified | Merge/context/split rules and no minimum duration; AT-05. |
| FR-10 | Retained, expanded | Coverage, evidence availability, score meaning and candidate status; AT-06/07/08. |
| FR-11 | Retained, expanded | Manual addition plus editing/removal/selection, revisions and locks; AT-07. |
| FR-12 | Re-scoped explicitly | External source link required; optional embedded/local preview deferred; AT-08. |
| FR-13 | Retained, clarified | Actual supported source heights, deterministic Best, conversion disclosure; AT-09. |
| FR-14 | Retained with capability boundary | Selected ranges plus necessary overhead; fail when partial retrieval is unsupported; AT-02/09/10. |
| FR-15 | Retained, specified | Separate/combined/both, source order, overlap union and failure semantics; AT-10/11. |
| FR-16 | Retained, strengthened | Persistent validated files, no overwrite, opaque file access; AT-12. |
| FR-17 | Retained, strengthened | Refresh/restart/reset semantics and safe cleanup; AT-12/13. |
| FR-18 | Retained, specified | Typed errors, bounded attempts, explicit partial results; AT-15. |
| FR-19 | Retained, clarified | Local processing, source-network access distinction, no AI services; AT-17. |

Added FR-20 through FR-25 cover cancellation, reconnect, manual ranges, diagnostics/capacity, immutable export plans, and export provenance. These close workflow gaps rather than create another product category.

### Original non-functional requirements

| v1 ID | v2 disposition |
|---|---|
| NFR-01 Performance | Retained; benchmark measurements separated by stage, aspirational target explicitly non-gating. |
| NFR-02 Resources | Retained; CPU baseline, bounded buffers, measured analysis memory target. |
| NFR-03 Usability | Retained; keyboard/default workflow, clear state/coverage/quality feedback. |
| NFR-04 Reliability | Retained; API/cancel timing, partial outcomes, publication/reset races. |
| NFR-05 Privacy | Retained; no telemetry/AI upload, explicit unavoidable platform requests. |
| NFR-06 Maintainability | Retained; module contracts, versioned algorithms, pins and diagnostics. |
| NFR-07 Compatibility | Retained; Windows x64, browser targets, dependency diagnostics and documented reference hardware. |
| NFR-08 Truthful output | Retained; measured labels and coverage limits, no fabricated accuracy/savings/ETAs. |

Added NFR-09 through NFR-11 specify storage limits, local-service security, and deterministic reproducibility.

### Other original sections

| Original sections | Review outcome |
|---|---|
| 1–3: introduction, goals, scope | Product purpose retained; mandatory/deferred scope unified and support boundary defined. |
| 4/10: workflow and UI | Unified in v2 section 5, including no-candidate/manual workflow and queue/reset behavior. |
| 7: proposed architecture | Converted into a concrete local-process architecture in v2 section 8. |
| 8–9: API and data | Replaced with typed lifecycle-aware contracts in v2 section 10. |
| 11: scoring/grouping guidance | Replaced with a reproducible baseline in v2 section 6. |
| 12–13: edge cases/security | Incorporated into v2 source/export/lifecycle/security contracts and adversarial acceptance tests. |
| 14/18: phases/coding-agent instructions | Reordered around media feasibility and an export vertical slice in v2 section 12. |
| 15: acceptance checklist | Expanded into traceable, measurable AT-01 through AT-20 in v2 section 13. |
| 16: risks | Retained and revised around empirical gates in v2 section 14. |
| 17: open decisions | Closed as baseline decisions or identified as environment facts, below. |

## Resolution of the nine original open decisions

1. **Hardware:** CPU-only baseline on Windows with 16 GB RAM; record exact hardware during the media spike. GPU optimization is deferred.
2. **Access:** Public completed sources without user authentication, DRM or extra access workarounds; capability-gated support.
3. **Chunks/concurrency:** 120-second core chunks, 30-second feature context, two decoded chunks maximum, one heavy worker job, bounded queue.
4. **Scoring:** Versioned deterministic acoustic heuristic with explicit normalization/defaults; calibration remains an experiment, not an unspecified product choice.
5. **Preview:** Timestamped external source link; embedded/local playback deferred.
6. **Output location:** Downloads known folder plus StreamScout, with trusted local configuration override and separate working root.
7. **Merge/split controls:** Deferred; manual edits/addition suffice. Automatic grouping and export overlap behavior are specified.
8. **Cancellation:** Required, with terminal states, acknowledgment/deadline targets, process-tree cleanup and partial-file rules.
9. **Concurrent sessions:** Exactly one active session; browser reconnect is supported, restart-resume is deferred.

## Scope trade-offs introduced by the revision

The baseline explicitly defers speech/laughter proxies and embedded/local previews, chooses accurate re-encoding over a fast-copy mode, limits automatic candidates to 30 minutes and supported source duration to 24 hours, and restricts export to SDR. These are documented engineering scope choices, not hidden implementation shortcuts. It adds manual ranges, cancellation, secure local access, stable edits, bounded retries and sidecars because they make the original workflow reliable and reviewable.

These decisions preserve both requested platforms, all three output modes, visual evidence when feasible, CPU operation, local processing and the original no-AI constraint. Phase 0 must still establish platform access and seeking on the actual machine. The finalized SRS is ready for that implementation work; it is not evidence that those gates already pass.
