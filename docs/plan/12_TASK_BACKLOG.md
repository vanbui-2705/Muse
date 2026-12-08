# Backlog task atomic theo dependency

Trạng thái: **implemented (`P0-01..15` & `P1-01..05` + `SPEC_06..13` `verified-runtime` local, 2026-12-07; cổng live `G2-provider` & `G3-live` chờ cấp API key thật)**. ID ổn định `P0-xx`, `P1-xx`. Xem bản đồ lát cắt chi tiết tại [00_SPEC_OVERVIEW.md](specs/00_SPEC_OVERVIEW.md) và báo cáo kiểm thử/benchmark tại [10_TEST_AND_RELEASE_PLAN.md](10_TEST_AND_RELEASE_PLAN.md).

| ID/priority | Depends | Task; expected files | Acceptance/test | Ước lượng |
|---|---|---|---|---|
| P0-01/P0 | — | Xác minh máy, FFmpeg build/license, SQLite version; `docs/plan/02`, ADR | Evidence + local smoke plan; chưa paid/live | 1–2 |
| P0-02/P0 | — | Chọn nguồn ví dụ, Meta LLM/TTS/media rights và budget; `docs/plan/02,13` | Capability/cost/rights và fallback ghi rõ | 2–4 |
| P0-03/P0 | — | Xác minh YouTube OAuth/quota/upload/account; `docs/plan/02,13` | Official docs + test plan, chưa upload | 1–2 |
| P0-04/P0 | P0-01 | Scaffold Vite/FastAPI/worker, config/health; `apps/web`, `apps/api` | Local startup, no secret in UI/log | 2–4 |
| P0-05/P0 | P0-04 | SQLite schema/migration, filesystem store; `apps/api/migrations,infrastructure` | Upgrade/restore fixture, FK/unique/path tests | 2–4 |
| P0-06/P0 | P0-05 | Durable queue/state/lease/cancel; `workflow,worker` | Two claimers, crash/restart/retry cap tests | 3–6 |
| P0-07/P0 | P0-05,P0-02 | Channel/profile/example import + evidence; `channels,api,web/features/channel` | CH-01 source/rights/duplicate/invalid input tests | 2–4 |
| P0-08/P0 | P0-06,P0-07 | Channel analysis + skill draft/edit/approve/version; `channels,providers,web/features/skill` | CH-02 evidence, inference flags, immutable approved version; fake/live separate | 3–6 |
| P0-09/P0 | P0-08 | Project/topic/script/storyboard revision; `content,web/features/script` | CT-01 skill binding, schema/claims, 409 stale revision tests | 3–5 |
| P0-10/P0 | P0-09 | Script approval và invalidation; `approvals,api,web` | Chỉ current revision được duyệt; edit hủy gate | 1–2 |
| P0-11/P0 | P0-10,P0-02 | TTS/media adapter, rights/usage; `providers,production` | Timeout/budget/license/error contracts; fixture/live tách | 3–6 |
| P0-12/P0 | P0-11 | Manifest/timeline/FFmpeg render; `production,worker,tests/media` | Validated argv/path, MP4 9:16 audio/subtitle + ffprobe; cancel/timeout | 4–8 |
| P0-13/P0 | P0-12 | QA, preview, scene edits, final approval/export; `production,approvals,web/features/review` | PR-01/QA-01 hash/revision/rights/cost, invalidation và export tests | 3–6 |
| P0-14/P0 | P0-13,P0-03 | YouTube OAuth/adapter/upload/reconcile; `publishing,providers` | PU-01 fake timeout/duplicate/token/quota tests; live gate riêng | 3–7 |
| P0-15/P0 | P0-14 | Publish UI, E2E và release evidence; `web/features/publish,tests/e2e` | G3 platform ID/status/link từ authorized live upload; otherwise blocker | 2–5 |
| P1-01/P1 | G3 | Research collector/import, evidence/dedup; `research` | RE-01 source/time/rights/missing tests | 3–6 |
| P1-02/P1 | P1-01 | Opportunity score + versioned weights; `research` | RE-02 explainability, missing-data, confidence tests | 2–4 |
| P1-03/P1 | P1-02 | Strategy/calendar version/approval; `strategy,web` | ST-01 rollback và edit approval tests | 3–6 |
| P1-04/P1 | G3 | Authorized metrics snapshots; `analytics` | AN-01 missing≠zero, collection errors, time-series tests | 3–6 |
| P1-05/P1 | P1-03,P1-04 | Evidence-backed recommendation/experiment; `learning,web` | LE-01 age/sample/confounders và no-auto-activation tests | 3–6 |

`P0-01..03` là validation task; code chỉ từ `P0-04` sau plan approval. G3 live call cần ủy quyền riêng cho tài khoản và video cụ thể. P1 scheduling, notification, other platforms và scale cần backlog/ADR riêng khi được ưu tiên.
