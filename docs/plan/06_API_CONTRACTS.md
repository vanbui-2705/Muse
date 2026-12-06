# Muse API contracts dự kiến

Trạng thái: **proposed**, base `/api/v1`, JSON UTF-8; không endpoint nào đã implement. Studio gọi duy nhất Muse API. P0 local một operator; trước multi-user cần auth/workspace isolation. `actor_id` trong approval lấy từ session server-side, không tin payload. Mutating request có `Idempotency-Key` khi tạo job/publish, `If-Match` hoặc `expected_revision` khi sửa bản; API trả `409 revision_conflict` khi stale. Dùng ID opaque, timestamps UTC.

| Method/path | Input/đầu ra chính | Guard/lỗi quan trọng |
|---|---|---|
| `POST /channels`, `GET /channels/{id}`, `POST /channels/{id}/oauth/start`, `GET /channels/{id}/oauth/callback` | `name,platform,profile` → `channel_id,status`; luồng OAuth server-side | Platform P0 là YouTube; kiểm tra CSRF `state` + khớp `external_channel_id`; không trả OAuth token ra client. |
| `POST /channels/{id}/examples` | `source_type,source_ref,rights_basis,observed_at,metadata` → example ID | `422` thiếu source/rights, `409` trùng. Upload file qua endpoint riêng có size/MIME/path bounds. |
| `POST /channels/{id}/analysis-runs`, `GET /jobs/{id}` | job ID/status → observations/evidence refs | Budget/provider unavailable, retry/cancel; manual observations fallback rõ. |
| `POST /channels/{id}/skill-versions`, `PATCH /skill-versions/{id}`, `POST /skill-versions/{id}/approve` | draft rules + evidence → version/status | `409` stale/approved immutable; approval chỉ khi evidence và schema hợp lệ. |
| `POST /projects`, `GET /projects/{id}` | `channel_id,skill_version_id,topic` → project/status | Skill phải approved và thuộc channel; ID version gắn bất biến. |
| `POST /projects/{id}/script-runs`, `POST /projects/{id}/script-revisions`, `POST /projects/{id}/script-approval` | job/draft revision/decision | Revision mới invalidates script approval; `409` stale. |
| `POST /projects/{id}/metadata-revisions`, `POST /projects/{id}/manifests` | title/description/thumbnail hoặc scene edits → metadata/manifest revision mới | `If-Match` current revision; invalidates affected final approval/render, chỉ rerender phần phụ thuộc nếu an toàn. |
| `POST /projects/{id}/assets` | Multipart media → asset metadata/provenance | Size/MIME/path/rights bounds; không trả absolute path. |
| `POST /projects/{id}/renders`, `GET /projects/{id}/artifacts/{artifact_id}/stream`, `POST /projects/{id}/export` | job ID; stream preview/export gói MP4 + metadata đã QA | Cần script approval đúng revision; manifest validate; download/export path managed. |
| `POST /projects/{id}/final-approval` | `render_artifact_id,render_hash,metadata_revision,decision` → approval | QA passed, hash/revision hiện tại; `409` nếu thay đổi. |
| `POST /projects/{id}/publish`, `GET /projects/{id}/publish-attempts`, `POST /publish-attempts/{attempt_id}/reconcile` | attempt/job/status/external ID; đối soát `unknown` | Cần final approval đúng bản; OAuth/quota preflight; unknown phải qua `reconcile`, không tự tạo attempt mới. |
| `POST /jobs/{id}/cancel`, `GET /jobs/{id}` | `status,step,attempt,progress,error_code,output_refs` | Cancel idempotent; output refs chỉ loại client được phép xem. |
| `GET /settings/providers`, `PUT/DELETE /settings/providers/{provider}/credentials`, `POST /settings/providers/{provider}/verify` | Trạng thái cấu hình/capability; cập nhật secret write-only | Không bao giờ trả ngược chuỗi secret; `409` nếu nguồn bị khóa bởi `env`. Chi tiết tại [20](20_PROVIDER_AND_SECRET_SPEC.md). |
| `GET /settings/budgets`, `PUT /settings/budgets` | `per_project_minor,per_run_minor,currency` | Lưu integer minor units + `currency`, dùng `If-Match`; đổi trần ghi `audit_events`. |

P1: `/research-runs`, `/findings`, `/strategy-versions`, `/calendar-entries`, `/analytics-snapshots`, `/recommendations` chỉ mở cùng slice, không dựng endpoint rỗng trong MVP. API không trả secret, local absolute path hoặc raw provider payload nhạy cảm.

## Payload minh họa

```json
POST /api/v1/projects
{"channel_id":"ch_01","skill_version_id":"skill_01_v1","topic":"Một chủ đề cho kênh A"}

201 Created
{"id":"pr_01","status":"draft","skill_version_id":"skill_01_v1","metadata_revision":1}
```

```json
POST /api/v1/projects/pr_01/final-approval
{"render_artifact_id":"art_02","metadata_revision":3,"decision":"approve"}

200 OK
{"approval_id":"ap_02","render_hash":"sha256:...","metadata_revision":3,"status":"approved"}
```

```json
202 Accepted
{"job_id":"job_12","status":"queued","status_url":"/api/v1/jobs/job_12"}
```

Publish request minh họa: `POST /api/v1/projects/pr_01/publish` với header `Idempotency-Key: publish-pr_01-art_02-meta_3`, body `{"approval_id":"ap_02","account_id":"acct_01"}`. Response `202` trả `attempt_id`, `status_url` và `status=pending`; nếu outcome không rõ, GET attempt trả `unknown` với `reconciliation_required=true`, không cấp nút tạo upload mới. Đây là Muse API contract dự kiến, **không** khẳng định YouTube hỗ trợ idempotency key này.

Error envelope: `{"error":{"code":"revision_conflict","message":"...","correlation_id":"...","retryable":false}}`. `400` malformed, `401/403` auth/permission khi có multi-user, `404` không thấy, `409` state/revision/idempotency conflict, `422` validation, `429` budget/rate-limit mapped, `503` provider unavailable. Không che unknown publish bằng `500` chung. P0 chọn **polling** `GET /jobs/{id}` (đề xuất để tránh reconnect state), UI poll có backoff và dừng theo terminal state; SSE chỉ sau UX/reconnect validation. Nếu chọn SSE, phải có event ID/replay hoặc luôn re-fetch snapshot sau reconnect.
