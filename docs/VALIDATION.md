# Phase 0 — V4 evidence and technical validation

Planning only. Architecture authority: `docs/ARCHITECTURE_V4.md`. Check first-party docs/source and, in a later authorized phase, runtime. Label every claim `verified docs`, `verified source`, `verified runtime` or `unknown`; record version/date and a URL or file:line. Do not substitute a README feature list for a tested capability.

## Local media toolchain

- Verify FFmpeg/ffprobe installation, version, license/build configuration and codecs needed for a local 9:16 MP4 with speech and subtitles on the target Windows machine. Check safe argument-array invocation, managed input paths, timeouts and process cancellation.
- Compare packaged Python libraries only for narrowly needed functions (media metadata, subtitle alignment, audio handling, filesystem atomicity). Pin versions after compatibility and license review; avoid a required application-level video dependency.
- Define a minimal smoke test: supplied script, licensed/local media and speech, versioned manifest, deterministic parameters, render, ffprobe QA, checksums, resource measurements. Execute only after the planning stage and without paid APIs by default.
- MoneyPrinterTurbo audit in `docs/plan/16_MPT_REUSE_AUDIT.md` is historical reference to techniques, not a library selection, runtime dependency or acceptance gate. Its former local clone is no longer present in this workspace.

## SQLite workflow and persistence

- Validate WAL behavior on a single host: atomic claim, lease ownership, busy timeout, short transactions, heartbeat/lease expiry, bounded retries, cancellation and concurrent API/worker access. Test restart after work before and after output commit.
- Select migration approach using schema complexity and testability; SQLAlchemy/Alembic are candidates, not mandatory. Validate backup using a consistent SQLite backup mechanism and coordinated asset snapshot/restore. Measure contention on target hardware before proposing a broker/database migration.
- Keep schedule records durable in SQLite and designate one scheduler owner. Specify idempotency for local artifacts and unknown external outcomes separately.

## Providers and official platforms

- Verify the initial channel-analysis inputs: user-provided examples or authorized owned-channel data, source IDs/URLs, rights/terms, observation time, and which content fields are actually available. Separate observed facts from LLM-inferred audience/style; require operator review before activating a Channel Skill.
- Validate Meta Model API as the first LLM candidate (Muse Spark) and optional image-generation candidate (Muse Image): account access, SDK/API identity, model capability, timeout/rate-limit behavior, terms, cost and data handling. Validate a TTS path separately. Manual script/audio input is a separate offline fallback, not proof of automated generation. Muse Code CLI is for development, not a production backend dependency; Muse Video API availability remains unknown until official documentation supports it.
- Verify media source license, attribution, allowed use, provenance and available search/download interface. For generated images/video, verify provider terms and explicit spend limits; optional video generation remains deferred.
- Verify YouTube Data documentation, OAuth scopes, owned-account eligibility, upload capability, quotas, metadata/media constraints and error/reconciliation paths **before the first end-to-end publish release**. Scheduling, market competitor observations and YouTube Analytics metrics are separate later validations; do not make them prerequisites for the first authorized upload. Other platforms remain deferred.
- No unofficial scraping, undocumented publishing endpoint, credential use or paid API call in planning. Export/manual upload remains the product fallback.

## Target environment and UI

- Record actual OS, Python/Node versions, CPU, RAM, disk, network and budget. The 1–3 GB application baseline in product requirements is a hypothesis, not a release guarantee.
- Select a React component library only after checking accessibility, license, package maintenance and Vite/TypeScript compatibility. Choose SSE or polling after specifying progress ordering, reconnect and missed-event behavior.

## Evidence register

| Claim / decision | Evidence URL or file:line | Version/date | Status | Impact | Next action |
|---|---|---|---|---|---|
| FFmpeg toolchain works on target Windows machine | Pending | Pending | unknown | Render gate | Run authorized local smoke test |
| SQLite queue meets one-worker reliability and contention needs | Pending | Pending | unknown | Durable workflow | Build/test atomic claim and crash matrix |
| First LLM/TTS paths meet topic-to-video journey within budget | Pending | Pending | unknown | Automated first slice | Choose provider and verify cost/terms |
| Channel examples can be analyzed with clear provenance and rights | Pending | Pending | unknown | First Channel Skill gate | Validate manual import and official owned-channel fields |
| Official YouTube upload meets owned-account eligibility | Pending | Pending | unknown | First end-to-end publish gate | Review official docs; authorized owned-channel test later |
| Market data, opportunity scoring inputs and analytics are available | Pending | Pending | unknown | P1 upgrade | Validate after first video/publish journey |

Read-only research does not imply runtime verification. If a source is unavailable, record the blocked claim and exact later experiment. Reuse V1 as product input; follow V4 for architecture.
