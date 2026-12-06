# State machine, queue và video production

Trạng thái: **proposed**. Không LangGraph/Celery/Redis. `project.status`: `draft|script_review|production|final_review|approved|publishing|published|publish_unknown|failed|cancelled`. `job.status`: `queued|leased|retry_wait|succeeded|failed|cancelled`. `publish_attempt.status`: `pending|uploading|unknown|published|failed|cancelled`. Trạng thái của run/step ở [05](05_DATABASE_DESIGN.md); API job ở [06](06_API_CONTRACTS.md).

| Chuyển trạng thái project | Guard và side effect |
|---|---|
| `draft → script_review` | Approved skill version gắn project; topic hợp lệ; script revision sinh xong. |
| `script_review → production` | Script approval khớp current script revision; enqueue production job. |
| `production → final_review` | Manifest hợp lệ, output file atomic commit, ffprobe QA và report. Failure giữ checkpoint, cho retry step an toàn. |
| `final_review → approved` | QA passed; người dùng duyệt exact render hash + metadata revision. Sửa nội dung/metadata quay về review tương ứng và invalidate approval. |
| `approved → publishing → published` | Owned account/OAuth và approval còn hiệu lực; lưu operation key trước external call; external ID/status đã đối soát. |
| `publishing → publish_unknown` | Timeout/crash sau khi có thể đã gửi upload; khóa retry tới khi đối soát. |
| `draft/script_review/production/final_review → failed/cancelled` | Audit reason; cleanup temp an toàn, không xóa output đã chấp nhận. `published` là terminal; hủy lúc upload không đồng nghĩa đã hủy bài remote. |

## Queue và recovery

API tạo `workflow_run`, `workflow_step`, `job` trong một transaction ngắn. Worker claim một job đủ điều kiện bằng update có điều kiện (`queued|retry_wait`, `available_at<=now`, lease hết hạn), nhận `lease_owner/lease_until` và chỉ xử lý nếu update thắng. SQLite WAL vẫn một writer; bật busy timeout và giữ transaction ngắn. Heartbeat gia hạn khi owner còn đúng; worker cũ không được commit output sau khi mất lease. `attempt` có max, retry delay exponential + jitter có trần; permanent error dừng. Cancel flag được kiểm tra trước side effect và trong subprocess; hết lease sau crash trả về queue chỉ với step idempotent. Mọi output ghi file tạm → fsync/atomic rename khi phù hợp → checksum → DB checkpoint; restart quét orphan temp. Test cạnh tranh trên Windows trước khi khẳng định queue đủ dùng. Nguồn kỹ thuật: [SQLite WAL](https://sqlite.org/wal.html), [RETURNING](https://sqlite.org/lang_returning.html).

```mermaid
sequenceDiagram
  actor User
  participant UI as Muse Studio
  participant API as Muse API
  participant DB as SQLite
  participant W as Worker
  participant F as FFmpeg
  User->>UI: Approve script revision
  UI->>API: POST render
  API->>DB: Commit job + checkpoint
  API-->>UI: 202 job_id
  W->>DB: Atomic claim + lease
  W->>F: Render controlled manifest
  F-->>W: Temp MP4
  W->>DB: Commit artifact/checksum/QA
  UI->>API: Poll job/project
  API-->>UI: final_review + preview
```

```mermaid
sequenceDiagram
  participant W as Worker
  participant DB as SQLite
  participant Y as YouTube API
  W->>DB: Reserve operation_key + attempt
  W->>Y: Start/resume authorized upload
  Y--xW: Network timeout after request
  W->>DB: attempt=unknown, project=publish_unknown
  Note over W,DB: No automatic second insert
  W->>Y: Reconcile session/external hint when supported
  alt Remote post confirmed
    W->>DB: Save external_id + published
  else Outcome still ambiguous
    W->>DB: Keep unknown; require operator review
  end
```

## VideoManifest v1 và QA

Manifest bất biến chứa `schema_version=1`, project/skill/script revision IDs, output format/dimension/fps/duration target, scene order, asset refs + hashes/rights, audio cue intervals, subtitle cue intervals, transition template IDs và renderer/tool version. Validator kiểm tra ID/path trong managed root, tồn tại và checksum asset, scene/cue liên tục không âm/chồng trái quy tắc, giới hạn duration/size và template allowlist. Python dựng argv FFmpeg từng token, không `shell=True` hoặc shell string từ LLM. TTS/audio duration quyết định timing thực; phụ đề dùng cue đã xác thực. ffprobe kiểm tra stream, dimension, duration, audio presence; human QA kiểm tra nội dung/factuality/âm nghe được/quyền. Không hứa byte-identical render nếu chưa chứng minh; reproducible nghĩa cùng manifest/input/tool build cho output đạt cùng thuộc tính đã định.

## Publish failure path

Lưu approval và `operation_key` duy nhất trước upload. Resumable upload là phương án cần xác minh theo [YouTube guide](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol). Nếu lỗi trước request có thể retry; nếu đã gửi và kết quả không rõ, đánh `unknown`, giữ session/external hint và gọi bước đối soát có bằng chứng. Không tự gọi `videos.insert` lần hai chỉ vì timeout. Khi xác nhận remote có bài, lưu ID/link và `published`; khi xác nhận chắc chắn không có bài mới cho phép manual retry với audit. Scheduling later cần một scheduler owner, time zone rõ và approval vẫn còn hiệu lực lúc đăng.
