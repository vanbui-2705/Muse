# Muse AI — Architecture V3

> **Historical architecture. Superseded by [Architecture V4](ARCHITECTURE_V4.md).** V3's optional MoneyPrinterTurbo adapter and other stack choices are not current instructions. Preserve this file only for decision history.

Status: historical, superseded by V4. This was a proposed baseline for detailed planning, not implemented or benchmarked. It superseded Genfeed-based V1 architecture at the time; product intent was retained.

## System context
```mermaid
flowchart TD
 UI[React Vite Studio] --> API[FastAPI modular monolith]
 API --> DB[(SQLite WAL)]
 API --> FS[Local asset storage]
 API --> JOB[Durable jobs and workflow]
 JOB --> W[Single background worker]
 W --> DB
 W --> FS
 W --> R[Research / Strategy / Content]
 W --> P[Production adapter / FFmpeg]
 W --> S[Publishing / Analytics / Learning]
 R --> EXT[Official APIs / LLM providers]
 P --> EXT
 S --> EXT
 API --> UI
```
UI communicates via REST and SSE (polling fallback). Dev ports UI 5173/API 8000, loopback by default; worker no public port. One codebase and shared domain model, separate runtime processes only for API and jobs. Scheduler has one owner; durable due jobs in database. No distributed queue initially.

## Stack decisions
React + Vite + TypeScript + Tailwind (shadcn/ui optional); FastAPI, Pydantic, SQLAlchemy, Alembic; Python version selected after dependency compatibility (3.11 proposed); SQLite WAL; local storage; Python worker and persistent state machine; APScheduler optional for wakeups, database holds durable schedules; FFmpeg/ffprobe; optional MoneyPrinterTurbo adapter; Pytest and Vitest; Git. Pin tested versions and lock dependencies. Docker optional, not prerequisite. Production public deployment requires separate security and database assessment.

## Domain boundaries and contracts
- Channels: owns Channel DNA/version and platform account metadata.
- Research: owns evidence, source retrieval, normalized observations, opportunity scores; produces typed opportunity IDs.
- Strategy: consumes opportunities and channel profile versions; owns strategy/pillars/calendar and approvals.
- Content: owns idea/script/storyboard revisions, claim provenance and metadata.
- Production: consumes immutable storyboard/production spec, owns scenes, assets, timeline manifest, render and technical QA. Provider adapter accepts normalized input and returns asset references, status, cost and errors. MoneyPrinterTurbo never owns Muse workflow or database.
- Publishing: owns approval validation, schedules, upload attempt IDs, remote IDs and uncertain outcomes. Official API adapters only.
- Analytics: owns snapshots with metric definitions, timestamps, attribution windows, data completeness.
- Learning: consumes historical observations, proposes hypotheses, experiments and new strategy versions; does not overwrite approved strategy.
- Core: persistence, jobs, configuration, events, storage, provider registry, security, usage limits.

## API candidates (contracts to refine)
`/api/v1/channels`, `/research/runs`, `/opportunities`, `/strategies`, `/content`, `/production/projects`, `/renders`, `/approvals`, `/publish-jobs`, `/analytics/snapshots`, `/learning/recommendations`, `/jobs`, `/jobs/{id}/events`, `/settings`. Async writes return 202 + job ID where applicable; define typed request/response and error envelopes, pagination, cancellation, idempotency and revision conflicts. Do not promise endpoint availability until implemented.

## Persistence candidates
Channels: channels, channel_profiles, channel_accounts. Research: research_runs, research_sources, opportunities. Strategy: strategies, content_pillars, content_plans. Content: content_ideas, scripts, storyboards. Production: video_projects, scenes, assets, renders. Publishing: approvals, publish_jobs, published_posts. Analytics: analytics_snapshots, content_metrics. Learning: experiments, insights, recommendations. Core: jobs, job_attempts, workflow_runs, workflow_steps, usage_costs, settings, event/outbox records if justified. Specify keys, FKs, uniqueness, ownership, UTC timestamps, migrations, deletion/retention and indexes; avoid duplicating equivalent tables. Store binary assets outside DB; relative paths, checksums, MIME and provenance, atomic write then register. Secret values outside ordinary settings rows.

## Durable workflow
```text
DRAFT -> RESEARCHED -> PLANNED -> SCRIPT_READY -> SCRIPT_APPROVED
 -> ASSETS_READY -> RENDERED -> QA_PASSED -> APPROVED
 -> SCHEDULED -> PUBLISHING -> PUBLISHED -> MEASURED
```
Stages may be skipped explicitly for manual topic flow; define transition guards and revision invalidation. Separate business status from job status (`queued`, `running`, `retry_wait`, `succeeded`, `failed`, `cancelled`). Atomically claim due jobs using short transactions, lease expiry/heartbeat and attempt count. Bound retry with backoff, timeouts and provider limits. Resume from persisted checkpoints; cleanup orphan temp files. Use unique operation keys, verify remote status before repeating ambiguous publishing calls; never promise exactly-once across external APIs. SQLite busy timeout, short writes, single-host and one worker initially. Test crash after remote success before local commit.

## Production
Typed scene manifest: scene order, duration, visual asset, narration asset, subtitle cue timestamps, crop/fit, transitions, audio mix, output spec and revision. Render using FFmpeg or validated adapter; no shell interpolation of user input. Cache by normalized inputs + provider/model/version; prevent stale cache when revisions change. Per-scene retry, deterministic assembly, ffprobe QA for dimensions/duration/streams, clipping and subtitle bounds. Rights metadata and cost limit before expensive calls. Always offer a simple template and stock/user-provided media fallback.

## Deployment and security
Local loopback only by default. Restrict CORS and file paths; validate uploads, URLs, file sizes and media type. Treat fetched content as untrusted data, protect against SSRF and prompt injection; tool and agent allowlists. OAuth token storage via appropriate OS secret store or encrypted configuration; no secrets committed. Public hosting requires TLS, authentication/authorization, rate limits, tenant isolation if applicable, backups and restore test. Logs structured with job/run IDs; exclude secrets and unnecessary personal data. Cost caps, provider throttling and kill switch. SQLite backup via supported consistent backup mechanism; assets and DB restored together.

## Repo layout
```text
muse-ai/
  frontend/src/{pages,components,features,hooks,services}/
  backend/muse/{core,modules,integrations,providers,workers}/
  backend/migrations/
  backend/tests/
  backend/pyproject.toml
  templates/
  scripts/
  storage/  # ignored runtime data
  docs/{plan,adr}/
  AGENTS.md
  .env.example
  .gitignore
```
Create folders when used. Keep one owner per domain and no duplicate orchestrators. Scale to PostgreSQL/Redis/distributed workers/object storage only when measured concurrency, reliability or deployment needs justify it.
