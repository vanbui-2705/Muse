# Implementation roadmap — V4 baseline to refine

Planning document, not a commitment to dates or implementation. `docs/ARCHITECTURE_V4.md` is authoritative. The detailed backlog and estimates belong in `docs/plan/`. Every phase needs deliverables, dependencies, acceptance tests, recovery behavior and an exit gate. No application repository is the foundation; use packaged libraries and FFmpeg/ffprobe as appropriate.

| Phase | Deliverable | Exit gate |
|---|---|---|
| 0 — Validation | Verify Windows, FFmpeg/ffprobe, SQLite queue, Meta Model API/TTS candidates, channel-example access/rights and official YouTube OAuth/upload/quota requirements | Evidence register and ADRs; no unverified required dependency or paid/live publish call |
| 1 — Channel A and Channel Skill | One first-party repo; local Vite/FastAPI/worker, SQLite jobs/files; create owned channel, import authorized examples, analyze channel identity, propose/edit/approve versioned Channel Skill | UI shows evidence behind skill; skill version is approved and bound to a project; atomic claim/restart recovery tested |
| 2 — Video production and review | Channel Skill + topic → script/storyboard → script approval → assets/voice/subtitles → versioned VideoManifest → FFmpeg render → QA → scene/content edits → final approval → MP4/metadata export | 9:16 MP4 with audible narration/timed subtitles; rights/cost visible; approved revisions and per-scene retry/cancel/restart tested. Fixture and real provider gates reported separately |
| 3 — Owned-channel publishing | Official YouTube OAuth/API adapter, upload after exact final approval, platform ID/status and unknown-outcome reconciliation; export fallback | Authorized owned-channel live test only after separate user authorization; no duplicate post on ambiguous result. This is the first requested end-to-end release gate |
| 4 — Market intelligence | Permitted market/competitor evidence, dedup, explainable opportunity score, versioned strategy/calendar | Ranked topics link to dated evidence; human-reviewed strategy can propose future Channel Skill revisions |
| 5 — Analytics and learning | Owned-channel metric snapshots, content attributes, experiments and recommendations | Missing metrics and uncertainty represented; recommendation cites evidence and requires approval before changing strategy/skill |
| 6 — Optional scale | Other platforms, scheduling if supported, or infrastructure migrations | Measured trigger, ADR and compatibility plan before implementation |

The first **technical** gate is reviewed manual export; the first **end-to-end product** gate includes one authorized official YouTube publish. A failed/blocked OAuth or API validation keeps export available but does not count as completion of the requested publish journey. Channel analysis and approved Channel Skill, two approval types (script and final render), media rights, budget visibility, technical QA and recovery belong before that gate. Market research/opportunity scoring, performance analytics and learning are upgrades after the channel-specific video/publish loop works.

## Testing and validation

Unit tests: scoring, manifest validation, transitions, revision invalidation and budgets. Integration tests: SQLite migrations/queue contention/lease recovery, filesystem atomicity, mocked provider contracts, API/SSE or polling. Render fixture: FFmpeg/ffprobe output dimensions, duration, audio stream and subtitle timing. End-to-end: fake providers first; separately authorized live smoke test. Publishing: duplicate/unknown outcome, expired approval, token expiry, quota and rate-limit paths. Security: path traversal, untrusted URLs, prompt injection and secret leakage. Measure RAM/CPU/disk/render time only on the target machine; do not turn the 1–3 GB hypothesis into a guarantee.

## Delivery discipline

Each task has ID, prerequisites, expected files, acceptance tests, estimate range and uncertainty. Build small vertical slices and keep Muse domain rules independent of provider SDKs. Do not label fixture-generated output as proof of automatic generation from arbitrary topics. No deployment or public publishing without explicit authorization.
