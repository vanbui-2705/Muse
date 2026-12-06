# Muse AI — Architecture V4

Status: **proposed planning baseline**. Product direction: **Autonomous Content Factory**. Architecture: **local-first modular monolith**. Repository strategy: **one first-party `muse-ai` repository**. This document supersedes the architecture in V3 and V1; the product requirements in V1 remain input to traceability. None of the proposed components is claimed to be implemented.

## 1. Architecture decisions

1. Muse AI is an independent product and owns its domain model, workflow, UI and business logic.
2. No application repository is the platform foundation. Genfeed is excluded; MoneyPrinterTurbo is neither a required runtime dependency nor a foundation; Postiz is excluded from MVP.
3. MoneyPrinterTurbo source and documentation may be consulted only as optional technical reference. Do not import its application code into Muse or mass-clone/fork application repositories.
4. Reuse proven packaged libraries, SDKs, command-line tools and official APIs. Build Muse-specific domain logic in-house.
5. Start with one local-first modular monolith, one API process and one worker process. Add distributed infrastructure only after measured need and an ADR.

## 2. Product boundary

**First end-to-end path:** `Owned channel setup → analyze channel examples → approve versioned Channel Skill → topic → script/storyboard → production → QA → edit/review → final approval → official publish`.

**Later improvement loop:** `Market/competitor research → opportunity scoring → strategy/calendar → performance analytics → learning recommendations → human-reviewed Channel Skill/strategy revision`.

MVP focuses on AI-assisted faceless short-form video for one operator and one owned YouTube channel. Channel analysis uses user-provided examples or authorized official API data; market research is a later upgrade. The first release aims to publish one approved video through the official API after access and OAuth validation. Export remains a fallback and a separate technical gate, not a substitute for the requested publish journey.

## 3. Components and ownership

### 3.1 Muse Studio

React, Vite, TypeScript and Tailwind CSS. Select a component library during technical validation. The Studio calls only the Muse API; provider keys and social API calls stay server-side.

First-release screens: channel setup/example import, analysis evidence and Channel DNA, proposed/approved Channel Skill editor, topic/script/storyboard review, video project/render progress, QA/final approval, publish status and settings/provider credentials. Research/opportunity, strategy/calendar and performance dashboards are later upgrades. Implement only screens needed by each vertical slice.

### 3.2 Muse Core

Python, FastAPI and Pydantic. Choose SQLAlchemy/Alembic only after validating the schema/migration approach; do not assume they are mandatory. Domains: `channels`, `content`, `production`, `publishing`, `approvals`, `providers`, `workflow`, then `research`, `strategy`, `analytics`, `learning` as the corresponding slices arrive. `channels` owns Channel DNA, authorized example observations and versioned `ChannelSkill`; `content` binds each project to one approved skill version. The skill is declarative guidance (audience, topic scope, hooks, script structure, voice, visual rules, constraints and QA criteria), not executable provider code or arbitrary shell instructions. Each domain owns its business rules and records; domains remain modules in one deployable backend.

### 3.3 Workflow and background jobs

Use a persisted state machine and SQLite-backed queue. MVP does not require LangGraph, Celery or Redis. Required behavior: durable jobs; atomic claim and lease; bounded exponential retry; timeouts; cancellation; external-effect idempotency keys; per-step checkpoints/output references; expired-lease recovery on restart. Begin with one worker and one concurrent render. Validate SQLite WAL single-writer behavior with short write transactions and controlled write contention. A measured bottleneck plus ADR is required before PostgreSQL/Redis migration.

### 3.4 Database and files

SQLite WAL holds channel profiles, example observations, Channel Skill versions/approvals, content revisions linked to an immutable skill version, video projects/scenes, asset metadata, workflows/jobs, approvals, publishing records, usage/cost, audit events and settings. Add research, strategy, analytics and learning tables when those slices are implemented. Store media on the local filesystem; metadata contains managed relative path, checksum, size, MIME type and provenance. Keep secrets outside ordinary settings rows. Back up database and media consistently and test restoration.

### 3.5 Video engine

Muse owns orchestration and the versioned `VideoManifest`/timeline schema. FFmpeg and ffprobe are external media tools. The pipeline is: approved `ChannelSkill` version + topic → generated, validated script → script review → storyboard/scenes → assets → TTS → audio timing → timeline → subtitles/alignment → render → technical QA → content QA → human edit/review → final approval → export/publish. A skill revision affects future projects but never silently changes an existing project's inputs; edits to script, scenes, render or metadata invalidate the relevant approval. The backend validates manifests and constructs parameterized FFmpeg argument arrays from controlled templates; LLM output cannot supply executable commands. Use per-project working directories, managed input paths, bounded file sizes/durations, process deadlines and cleanup policies. Render one project at a time initially.

### 3.6 AI providers

Thin typed adapters for actual LLM and TTS providers first; image generation when required; video generation and embeddings deferred unless validated need arises. Each adapter handles credentials, request/response normalization, timeout/retry, rate limits, usage/cost, provider/model metadata, capabilities and normalized errors. Keep the core independent of provider SDKs. Add a shared gateway only when multiple real providers justify it.

**Initial provider candidate:** Meta Model API for Muse Spark text/reasoning and Muse Image still-image generation, subject to account access, pricing, terms and an authorized smoke test. Muse Code CLI is a development tool, not the web application's runtime. The backend calls model APIs server-side, queues the production job, uses a validated TTS path and FFmpeg/ffprobe to assemble the final MP4, then exposes preview/download through Muse Studio. Do not assume Muse Video generation API is available; verify it separately before adding it to a production path. Sources: [Meta Model API quickstart](https://dev.meta.ai/docs/quickstart), [model list](https://dev.meta.ai/docs/models), [Muse Video announcement](https://ai.meta.com/blog/introducing-muse-image-muse-video-msl/).

### 3.7 Publishing

Muse owns approval checks, upload attempts, state and reconciliation. The first end-to-end release targets official YouTube publishing to an authorized owned channel; verify OAuth, quota, upload flow and permission requirements before implementation or live test. An export-only slice is a technical milestone and fallback. Scheduling and other platforms are deferred unless validated separately. Human approval binds to the exact content/metadata revision and render hash before an external write. Persist external IDs and operation keys; reconcile uncertain outcomes before retry to avoid duplicate posts. Use official APIs and platform rules.

### 3.8 Analytics and learning

Performance analytics and learning follow the first publish journey. Collect only authorized official API data or user-supplied data. Store timestamped metric snapshots with platform, post ID, metric name/value, `collected_at`, source, availability and collection error; preserve raw platform fields alongside normalized metrics. Learning compares content attributes with outcomes, considers sample size, content age and confounders, and proposes evidence-backed recommendations with confidence. Recommendations do not auto-activate strategy or Channel Skill; human approval creates a new version with rollback path. Model fine-tuning is outside MVP.

## 4. System flow

```mermaid
flowchart TD
  UI[Muse Studio] --> API[FastAPI Muse Core]
  API --> DOMAIN[Channel DNA / Channel Skill / Content / Approvals]
  API --> DB[(SQLite WAL)]
  API --> FS[(Local media files)]
  API --> JOB[Persisted workflow and SQLite jobs]
  JOB --> WORKER[Single worker]
  WORKER --> EXT[LLM / TTS / image providers]
  WORKER --> MEDIA[FFmpeg / ffprobe]
  WORKER --> OFFICIAL[Official publishing and analytics APIs]
  WORKER --> DB
  WORKER --> FS
  DB --> QA[QA and human approval]
  QA --> PUB[Publishing]
  PUB -. later .-> ANALYTICS[Analytics snapshots]
  ANALYTICS -. later .-> LEARN[Learning recommendations]
```

## 5. Local deployment

Development uses Vite on loopback port `5173`, FastAPI on loopback port `8000`, one worker without a public port, one SQLite file, a local media directory and FFmpeg installed on the host. Docker is optional. Progress uses SSE or polling after reconnection behavior is specified. Public/multi-user deployment requires a separate security and data-isolation decision.

## 6. Security and reliability

Keep secrets server-side in environment/OS secret storage or encrypted at rest; redact them from logs and browser responses. Add authentication and workspace isolation before multi-user deployment. Validate imports/uploads, media types, sizes, URLs and paths; limit FFmpeg inputs to managed assets. Treat external research text as untrusted and guard provider prompts against instruction injection. Never execute LLM-generated shell commands. Bound external calls and media subprocesses; audit approvals and publishing; use licensed media and official APIs. Test backup/restore together with restart, cancellation, lease expiry and ambiguous upload recovery.

## 7. Scaling path

After measurement and an ADR: SQLite → PostgreSQL; SQLite jobs → durable broker; local files → S3-compatible object storage; one worker → separate pools; one instance → multiple instances. Add vector search only for demonstrated semantic retrieval need. Do not preinstall future infrastructure.
