# SQLite schema, data dictionary và lifecycle

Trạng thái: **proposed logical schema**, chưa có migration. SQLite WAL trên một host; `TEXT` IDs là UUID/ULID do app tạo, time UTC ISO-8601, `INTEGER` cho boolean/timestamp định lượng khi cần, tiền là minor units hoặc decimal string kèm currency (không dùng float). `JSON TEXT` chỉ cho cấu trúc versioned được Pydantic validate; khóa tham chiếu chính vẫn là cột. `PRAGMA foreign_keys=ON` trên mọi connection. Không lưu binary media hoặc secret trong bảng thường.

```mermaid
erDiagram
  channels ||--o{ channel_examples : has
  channels ||--o{ channel_profile_versions : has
  channels ||--o{ channel_skill_versions : has
  channel_skill_versions ||--o{ video_projects : guides
  video_projects ||--o{ script_revisions : has
  video_projects ||--o{ metadata_revisions : has
  video_projects ||--o{ video_manifests : has
  video_manifests ||--o{ video_scenes : has
  video_projects ||--o{ render_artifacts : has
  video_projects ||--o{ approvals : needs
  video_projects ||--o{ publish_attempts : sends
  workflow_runs ||--o{ jobs : schedules
  media_assets ||--o{ render_artifacts : referenced_by
```

## P0 tables

| Table/owner | Cột cốt lõi (type) | Constraint/index và lifecycle |
|---|---|---|
| `channels`/channels | `id TEXT PK`, `platform TEXT`, `external_channel_id TEXT?`, `name TEXT`, `status TEXT`, `profile_json TEXT`, `created_at TEXT` | `UNIQUE(platform,external_channel_id)` khi có ID; `status=local|connected|disabled`; một kênh A đầu tiên. |
| `channel_profile_versions`/channels | `id TEXT PK`, `channel_id TEXT FK`, `version INTEGER`, `profile_json TEXT`, `created_at TEXT` | `UNIQUE(channel_id,version)`; append-only lịch sử Channel DNA/profile. |
| `channel_examples`/channels | `id TEXT PK`, `channel_id TEXT FK`, `source_type TEXT`, `source_ref TEXT`, `observed_at TEXT`, `rights_basis TEXT`, `metadata_json TEXT`, `asset_id TEXT? FK` | `UNIQUE(channel_id,source_type,source_ref)`; reject thiếu rights/source; chỉ ví dụ được phép. |
| `channel_observations`/channels | `id TEXT PK`, `example_id TEXT FK`, `field TEXT`, `value_json TEXT`, `kind TEXT`, `confidence TEXT?`, `created_at TEXT` | `kind=observed|inferred`; index `(example_id,field)`; inference không là fact. |
| `channel_skill_versions`/channels | `id TEXT PK`, `channel_id TEXT FK`, `version INTEGER`, `status TEXT`, `rules_json TEXT`, `evidence_json TEXT`, `approved_by TEXT?`, `approved_at TEXT?` | `UNIQUE(channel_id,version)`; `draft|approved|retired`; approved immutable; new edit = new version. |
| `video_projects`/content | `id TEXT PK`, `channel_id TEXT FK`, `skill_version_id TEXT FK`, `topic TEXT`, `status TEXT`, `current_script_revision_id TEXT?`, `metadata_revision INTEGER`, `created_at TEXT` | FK skill version immutable; `metadata_revision` trỏ revision mới nhất của bảng dưới; status enum ở [07](07_WORKFLOW_AND_PRODUCTION.md); index `(channel_id,created_at)`. |
| `script_revisions`/content | `id TEXT PK`, `project_id TEXT FK`, `revision INTEGER`, `script_json TEXT`, `storyboard_json TEXT`, `claims_json TEXT`, `created_at TEXT` | `UNIQUE(project_id,revision)`; append-only; current pointer ở project. |
| `metadata_revisions`/content | `id TEXT PK`, `project_id TEXT FK`, `revision INTEGER`, `metadata_json TEXT`, `sha256 TEXT`, `created_at TEXT` | `UNIQUE(project_id,revision)`; append-only title/description/thumbnail refs; final approval gắn revision + hash. |
| `media_assets`/production | `id TEXT PK`, `project_id TEXT? FK`, `kind TEXT`, `relative_path TEXT`, `sha256 TEXT`, `size_bytes INTEGER`, `mime TEXT`, `provenance_json TEXT`, `rights_basis TEXT`, `created_at TEXT` | Unique managed path; `size_bytes>=0`; path tương đối không `..`; index `(project_id,kind)`. |
| `video_manifests`/production | `id TEXT PK`, `project_id TEXT FK`, `schema_version INTEGER`, `revision INTEGER`, `script_revision_id TEXT FK`, `manifest_json TEXT`, `sha256 TEXT`, `created_at TEXT` | `UNIQUE(project_id,revision)`; immutable snapshot; refs tới asset/checksum. |
| `video_scenes`/production | `id TEXT PK`, `manifest_id TEXT FK`, `sequence INTEGER`, `scene_json TEXT`, `created_at TEXT` | `UNIQUE(manifest_id,sequence)`; scene snapshot của manifest, không chạy command từ JSON. |
| `render_artifacts`/production | `id TEXT PK`, `project_id TEXT FK`, `manifest_id TEXT FK`, `asset_id TEXT FK`, `render_hash TEXT`, `qa_status TEXT`, `created_at TEXT` | `qa_status=pending|passed|failed`; index `(project_id,created_at)`; artifact chỉ published sau file atomic rename. |
| `qa_reports`/production | `id TEXT PK`, `render_artifact_id TEXT FK`, `technical_json TEXT`, `content_json TEXT`, `rights_json TEXT`, `status TEXT`, `created_at TEXT` | `status=pending|passed|failed`; report versioned theo artifact; human check tách technical check. |
| `approvals`/approvals | `id TEXT PK`, `project_id TEXT FK`, `kind TEXT`, `script_revision_id TEXT?`, `render_artifact_id TEXT?`, `metadata_revision INTEGER?`, `render_hash TEXT?`, `status TEXT`, `actor_id TEXT`, `decided_at TEXT` | `kind=script|final`, `status=approved|rejected|invalidated`; check đúng fields theo kind; index `(project_id,kind,status)`; audit append-only qua event. |
| `workflow_runs`/workflow | `id TEXT PK`, `project_id TEXT? FK`, `kind TEXT`, `status TEXT`, `created_at TEXT`, `updated_at TEXT` | `status=queued|running|succeeded|failed|cancelled`; index `(project_id,status)`. |
| `workflow_steps`/workflow | `id TEXT PK`, `run_id TEXT FK`, `step_key TEXT`, `status TEXT`, `input_hash TEXT`, `output_refs_json TEXT`, `attempt INTEGER`, `updated_at TEXT` | `UNIQUE(run_id,step_key)`; `pending|running|succeeded|failed|cancelled`; checkpoint sau output commit. |
| `jobs`/workflow | `id TEXT PK`, `run_id TEXT FK`, `step_id TEXT FK`, `kind TEXT`, `status TEXT`, `lease_owner TEXT?`, `lease_until TEXT?`, `attempt INTEGER`, `max_attempts INTEGER`, `available_at TEXT`, `idempotency_key TEXT`, `payload_json TEXT`, `last_error_code TEXT?` | `UNIQUE(idempotency_key)`; index `(status,available_at)`, `(lease_until)`; `queued|leased|retry_wait|succeeded|failed|cancelled`. |
| `publish_attempts`/publishing | `id TEXT PK`, `project_id TEXT FK`, `approval_id TEXT FK`, `operation_key TEXT`, `status TEXT`, `external_id TEXT?`, `remote_url TEXT?`, `session_ref TEXT?`, `error_code TEXT?`, `created_at TEXT`, `updated_at TEXT` | `UNIQUE(operation_key)`, unique external ID khi có; `pending|uploading|unknown|published|failed|cancelled`; unknown cần đối soát. |
| `provider_usage`/providers | `id TEXT PK`, `provider_call_id TEXT`, `job_id TEXT? FK`, `provider TEXT`, `model TEXT`, `unit TEXT`, `quantity TEXT`, `cost_minor INTEGER?`, `currency TEXT?`, `cost_kind TEXT`, `observed_at TEXT` | `UNIQUE(provider_call_id,unit,cost_kind)`; `cost_kind=estimated|billed`; nhiều call trong một job vẫn ghi đủ. |
| `audit_events`/core | `id TEXT PK`, `entity_type TEXT`, `entity_id TEXT`, `action TEXT`, `actor_id TEXT`, `correlation_id TEXT`, `occurred_at TEXT`, `details_json TEXT` | Append-only; index `(entity_type,entity_id,occurred_at)`; redact secret. |

`video_projects.metadata_revision` cập nhật cùng transaction tạo `metadata_revisions` mới; đọc metadata theo `(project_id,metadata_revision)`, không sửa row cũ. `settings` chỉ lưu key/value không bí mật và version; token lưu OS secret store hoặc mã hóa với khóa ngoài DB sau thiết kế key lifecycle. Nếu chưa có kho phù hợp, nhập credential qua environment cho local dev, không lưu vào DB/browser.

## P1 additions, migration và backup

| Table/owner P1 | Cột cốt lõi (type) | Constraint/index và lifecycle |
|---|---|---|
| `research_runs`/research | `id TEXT PK`, `channel_id TEXT FK`, `status TEXT`, `started_at TEXT`, `finished_at TEXT?` | `queued|running|succeeded|failed|cancelled`; index `(channel_id,started_at)`. |
| `research_findings`/research | `id TEXT PK`, `run_id TEXT FK`, `source_ref TEXT`, `observed_at TEXT`, `raw_json TEXT`, `normalized_json TEXT`, `availability TEXT` | `UNIQUE(run_id,source_ref)`; raw evidence bất biến, normalized có schema version trong JSON. |
| `strategy_versions`/strategy | `id TEXT PK`, `channel_id TEXT FK`, `version INTEGER`, `status TEXT`, `rules_json TEXT`, `approved_at TEXT?` | `UNIQUE(channel_id,version)`; `draft|approved|retired`; approved immutable, rollback bằng version mới. |
| `calendar_entries`/strategy | `id TEXT PK`, `strategy_version_id TEXT FK`, `topic TEXT`, `planned_at TEXT`, `status TEXT` | `draft|approved|cancelled`; index `(strategy_version_id,planned_at)`. |
| `analytics_snapshots`/analytics | `id TEXT PK`, `platform TEXT`, `external_post_id TEXT`, `metric_name TEXT`, `value TEXT?`, `unit TEXT`, `collected_at TEXT`, `source TEXT`, `raw_json TEXT`, `availability TEXT`, `error_code TEXT?` | `UNIQUE(platform,external_post_id,metric_name,collected_at,source)`; `availability=available|missing|error`, missing `value=NULL`, không ghi 0 giả. |
| `learning_recommendations`/learning | `id TEXT PK`, `channel_id TEXT FK`, `evidence_json TEXT`, `confidence TEXT`, `status TEXT`, `proposed_change_json TEXT`, `created_at TEXT` | `draft|reviewed|accepted|rejected`; index `(channel_id,created_at)`; accepted chỉ mở draft strategy/skill mới, không tự kích hoạt. |

Migration có version, chạy một owner trước API/worker, test nâng cấp DB cũ và rollback/forward-fix. Backup dùng SQLite Online Backup API hoặc phương án đã xác minh, phối hợp snapshot media theo manifest/checksum; test restore vào thư mục sạch và mở project/preview. Không xóa asset còn được reference; cleanup chỉ asset tạm hết hạn và không có active lease. Xem [SQLite backup](https://sqlite.org/backup.html) và [WAL](https://sqlite.org/wal.html).
