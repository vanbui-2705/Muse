# SPEC 02 — Khởi tạo Dự án, Sinh Script/Storyboard và Cổng Duyệt Script (Phase 2A)

Trạng thái: **implemented (offline verified-runtime; live Meta API optional)** · Ngày cập nhật: 2026-12-06.
Phạm vi: Triển khai nửa đầu của giai đoạn sản xuất video (`P0-09`, `P0-10`), gồm tạo `VideoProject` gắn cứng với phiên bản `ChannelSkill` đã duyệt, sinh và chỉnh sửa `ScriptDraft` + `Storyboard` + `Claims/Sources` + `Metadata` theo revision bất biến, và khóa **Script Approval Gate** trước khi gọi các bước tốn phí tạo ảnh/voice/render.
Requirements giải quyết: `CT-01` và cổng duyệt đầu tiên của `QA-01`.
Nguồn quyết định liên quan: [ARCHITECTURE_V4.md](../../ARCHITECTURE_V4.md), [04_MODULE_DESIGN.md](../04_MODULE_DESIGN.md), [05_DATABASE_DESIGN.md](../05_DATABASE_DESIGN.md), [06_API_CONTRACTS.md](../06_API_CONTRACTS.md), [07_WORKFLOW_AND_PRODUCTION.md](../07_WORKFLOW_AND_PRODUCTION.md), [08_UI_UX_SPEC.md](../08_UI_UX_SPEC.md), [20_PROVIDER_AND_SECRET_SPEC.md](../20_PROVIDER_AND_SECRET_SPEC.md).
Tiền điều kiện: Đạt `Gate G1` ([SPEC_01](SPEC_01_FOUNDATION_AND_CHANNEL_SKILL.md)).
Ước lượng: **4–7 ngày công kỹ thuật**.

---

## 1. Kết quả người dùng nhìn thấy được (User-Visible Outcome)

1. Tại `/projects/new`, người vận hành chọn **Kênh A**, chọn một phiên bản `ChannelSkill` có trạng thái `approved` và nhập `topic` (kèm ghi chú/nguồn tham khảo tùy chọn). Hệ thống khóa vĩnh viễn `skill_version_id` cho dự án đó.
2. Bấm **Tạo Script & Storyboard**: worker kiểm tra trần ngân sách, gọi `LlmPort` theo đúng quy tắc của `ChannelSkill` đã gắn, sinh ra bản `revision = 1` gồm lời bình từng cảnh, mô tả hình ảnh dự kiến, danh sách các khẳng định cần nguồn (`claims`) và bộ tiêu đề/mô tả/hashtag nháp (`metadata_revision = 1`).
3. Tại `/projects/:id/script`, người vận hành đọc chi phí ước tính, kiểm tra từng claim, sửa trực tiếp lời thoại, thứ tự cảnh hoặc tiêu đề. Mỗi lần lưu tạo một bản ghi revision mới (append-only).
4. Khi hài lòng, người vận hành bấm **Approve Script**. Nếu sau khi duyệt lại sửa bất kỳ dòng nào của script, huy hiệu duyệt lập tức chuyển sang **`Invalidated`** và chặn không cho chuyển sang bước tạo media/render cho tới khi duyệt lại bản mới nhất.

---

## 2. Phân rã Module và Cấu trúc File bổ sung

```text
apps/
  api/
    migrations/
      0002_projects_scripts_and_approvals.sql
    muse/
      api/routes/{projects.py, approvals.py}
      application/use_cases/{project_uc.py, script_uc.py, script_approval_uc.py}
      domains/
        content/{models.py, rules.py, script_schema.py}
        approvals/{models.py, rules.py}
      worker/handlers/script_generation_handler.py
  web/
    src/
      features/
        projects/NewProjectPage.tsx
        script/{ProjectScriptPage.tsx, SceneListEditor.tsx, ClaimsPanel.tsx, MetadataDraftPanel.tsx}
```

---

## 3. Dữ liệu bền vững (SQLite Migration Đợt 2)

Theo định nghĩa tại [05_DATABASE_DESIGN.md](../05_DATABASE_DESIGN.md):

1. **`video_projects` (owner: `content`):**
   - `id TEXT PK`, `channel_id TEXT FK`, `skill_version_id TEXT FK`, `topic TEXT`, `status TEXT`, `current_script_revision_id TEXT? FK`, `metadata_revision INTEGER`, `created_at TEXT`.
   - Ràng buộc: `skill_version_id` không được cập nhật sau khi tạo; trạng thái khởi tạo là `draft`, chuyển sang `script_review` khi có `script_revisions` đầu tiên.
2. **`script_revisions` (owner: `content`):**
   - `id TEXT PK`, `project_id TEXT FK`, `revision INTEGER`, `script_json TEXT`, `storyboard_json TEXT`, `claims_json TEXT`, `created_at TEXT`.
   - `UNIQUE(project_id, revision)`; append-only (không bao giờ `UPDATE` nội dung của một revision đã ghi).
3. **`metadata_revisions` (owner: `content`):**
   - `id TEXT PK`, `project_id TEXT FK`, `revision INTEGER`, `metadata_json TEXT`, `sha256 TEXT`, `created_at TEXT`.
   - `UNIQUE(project_id, revision)`; cập nhật cùng transaction với `video_projects.metadata_revision`.
4. **`approvals` (owner: `approvals`):**
   - `id TEXT PK`, `project_id TEXT FK`, `kind TEXT` (`'script' | 'final'`), `script_revision_id TEXT? FK`, `render_artifact_id TEXT? FK`, `metadata_revision INTEGER?`, `render_hash TEXT?`, `status TEXT` (`'approved' | 'rejected' | 'invalidated'`), `actor_id TEXT`, `decided_at TEXT`.
   - Ràng buộc kiểm tra (`CHECK`): khi `kind = 'script'` thì `script_revision_id IS NOT NULL`.

### Cấu trúc `script_json`, `storyboard_json` và `claims_json` (Schema v1 đề xuất)

```json
{
  "script": {
    "schema_version": 1,
    "hook_text": "Bạn có biết vì sao lương tăng nhưng cuối tháng vẫn hết tiền?",
    "estimated_total_duration_seconds": 45,
    "scenes": [
      {
        "sequence": 1,
        "section": "hook",
        "narration_text": "Bạn có biết vì sao lương tăng nhưng cuối tháng vẫn hết tiền?",
        "on_screen_caption_hint": "Lương tăng ≠ Dư tiền",
        "estimated_seconds": 4
      }
    ]
  },
  "storyboard": [
    {
      "sequence": 1,
      "visual_intent": "Minh họa ví tiền rỗng cạnh hóa đơn mua sắm trên nền dọc 9:16 tối giản",
      "asset_mode": "generate_image"
    }
  ],
  "claims": [
    {
      "claim_id": "cl_1",
      "scene_sequence": 2,
      "statement": "Lạm phát lối sống khiến chi tiêu tăng theo thu nhập",
      "requires_source": false,
      "source_ref": null,
      "verification_note": "Khái niệm kinh tế phổ thông, không nêu số liệu định lượng"
    }
  ]
}
```

---

## 4. Quy tắc Nghiệp vụ & State Transitions

```mermaid
stateDiagram-v2
  [*] --> draft: POST /projects (khóa skill_version_id)
  draft --> script_review: Job sinh script thành công (hoặc nhập tay) -> tạo revision 1
  script_review --> script_review: Sửa script -> tạo revision N+1 & invalidate approval cũ
  script_review --> script_approved_ready: POST /script-approval khớp current_script_revision_id
  script_approved_ready --> script_review: Sửa script sau khi duyệt -> invalidate approval
```
*(Lưu ý lưu DB: trong `video_projects.status` theo [07_WORKFLOW_AND_PRODUCTION.md](../07_WORKFLOW_AND_PRODUCTION.md), dự án giữ `status="script_review"` kèm bản ghi `approvals(kind='script', status='approved', script_revision_id=current_script_revision_id)` làm điều kiện guard bắt buộc để chuyển `script_review → production` ở `SPEC_03`).*

### Các luật bắt buộc tại Domain (`content` & `approvals`)
1. **Ràng buộc Skill đã duyệt:** `POST /projects` từ chối với `409 skill_not_approved` nếu `skill_version_id` đang là `draft`/`retired`, hoặc `422` nếu không thuộc `channel_id` đã chọn. Sửa `ChannelSkill` tạo `v2` sau đó không bao giờ động tới `skill_version_id` của project cũ.
2. **Kiểm tra biên đầu vào & chống vi phạm quy tắc kênh:** `topic` rỗng hoặc vượt độ dài giới hạn trả `422`. Prompt gửi LLM nhúng `topic_boundaries` và `forbidden_phrases` từ `ChannelSkill`; kết quả LLM trả về được kiểm tra lại bằng Pydantic (thứ tự `sequence` liên tục từ `1..N`, không có câu chữ nằm trong danh sách cấm khai báo tường minh, các câu có số liệu khi `require_source_for_numeric_claims=true` phải xuất hiện trong `claims` kèm cảnh báo nếu `source_ref == null`).
3. **Cơ chế Invalidation tự động:** Khi tạo `script_revisions` mới (`revision = k + 1`) trong cùng một transaction SQLite:
   - Cập nhật `video_projects.current_script_revision_id` trỏ tới bản `k + 1`.
   - Chuyển mọi bản ghi `approvals` đang `approved` của project đó (`kind IN ('script', 'final')`) sang `status = 'invalidated'`.
   - Ghi `audit_events` (`action = 'approval_invalidated_by_script_edit'`).

---

## 5. Hợp đồng API Đợt 2 (Base `/api/v1`)

| Endpoint | Input chính | Output chính | Guard & Mã lỗi |
|---|---|---|---|
| `POST /projects` | `{channel_id, skill_version_id, topic}` | `201` `{id, status: "draft", skill_version_id, metadata_revision: 1}` | `409` nếu skill chưa `approved`; `422` nếu `topic` rỗng/quá dài. Tự tạo `metadata_revisions(revision=1)` nháp từ topic. |
| `GET /projects`, `GET /projects/{id}` | — | `200` thông tin project, `current_script_revision`, `current_metadata_revision`, trạng thái `script_approval` và tổng chi phí đã dùng | — |
| `POST /projects/{id}/script-runs` | Header `Idempotency-Key`, `{guidance_note?}` | `202` `{job_id, status: "queued", status_url}` | Kiểm tra Budget Gate trước khi xếp hàng (`429 budget` nếu vượt trần). |
| `POST /projects/{id}/script-revisions` | Header `If-Match` (hoặc `expected_revision`), `{script, storyboard, claims}` | `201` `{id, revision, script_approval_status: "none"}` | `409 revision_conflict` nếu người dùng đang sửa trên bản cũ; tự động invalidate approval cũ. |
| `POST /projects/{id}/metadata-revisions` | Header `If-Match`, `{title, description, tags}` | `201` `{revision, sha256}` | Cập nhật `metadata_revision` mới nhất; nếu có `final_approval` (từ `SPEC_03`) thì tự động invalidate. |
| `POST /projects/{id}/script-approval` | `{script_revision_id, decision: "approve" \| "reject", note?}` | `200` `{approval_id, status, script_revision_id, decided_at}` | `409 stale_script_revision` nếu `script_revision_id != project.current_script_revision_id`; `422` nếu còn claim bắt buộc nguồn chưa được người vận hành xác nhận/gắn nguồn. |

---

## 6. Màn hình `Muse Studio` Đợt 2

1. **`/projects/new`:** Chọn kênh sở hữu → dropdown chỉ liệt kê các phiên bản `ChannelSkill` đã `approved` (mặc định chọn bản mới nhất) + tóm tắt nhanh các quy tắc chính của skill → ô nhập `topic` → hiển thị chi phí ước tính bước viết script.
2. **`/projects/:id/script`:**
   - **Thanh tiêu đề cố định:** Tên project, huy hiệu khóa `ChannelSkill v1`, chọn xem lịch sử `Revision #1..#k`, tổng chi phí ước tính/đã dùng và trạng thái duyệt (`Chưa duyệt` / `Đã duyệt Revision #k` / `Đã mất hiệu lực do chỉnh sửa`).
   - **Cột chính:** Danh sách các cảnh (`Scene 1..N`) cho phép sửa `narration_text`, `on_screen_caption_hint`, `visual_intent`, thêm/xóa/đổi thứ tự cảnh.
   - **Cột phụ:** Khung kiểm tra **Claims & Nguồn** (cảnh báo màu vàng cho khẳng định chưa có `source_ref` để người dùng bổ sung nguồn hoặc sửa câu chữ) và khung **Metadata nháp** (`title`, `description`, `hashtags`).
   - ** Xử lý xung đột:** Nếu server trả `409 revision_conflict`, hiển thị hộp thoại báo có bản mới hơn trên server để tải lại, không ghi đè mù.

---

## 7. Kịch bản lỗi và Tiêu chí nghiệm thu (`SPEC_02`)

- [x] **AC-S2-01 (`CT-01` — Ràng buộc Skill Version bất biến):** Tạo project với `ChannelSkill` ở trạng thái `draft` bị từ chối `409`. Tạo project với `v1` (`approved`), sau đó tạo và duyệt `ChannelSkill v2` ở kênh A → project cũ vẫn giữ nguyên `skill_version_id` của `v1`.
- [x] **AC-S2-02 (`CT-01` — Schema & Claim Guard):** Khi `FakeLlmAdapter` hoặc input trả về JSON sai schema, cảnh bị trùng số thứ tự hoặc chứa số liệu không có bản ghi `claims`, hệ thống từ chối lưu hoặc gắn cờ chặn duyệt đúng quy tắc.
- [x] **AC-S2-03 (`QA-01` — Exact Revision Approval & Invalidation):** Duyệt `script_revision = 1` thành công; thử gửi lệnh duyệt cho `revision = 1` sau khi đã lưu `revision = 2` bị chặn `409 stale_script_revision`; ngay khi tạo `revision = 2`, bản ghi duyệt của `revision = 1` chuyển sang `invalidated`.
- [x] **AC-S2-04 (Concurrency `409`):** Mở hai request sửa script cùng truyền `expected_revision = 1`: request thứ nhất tạo `revision = 2`, request thứ hai nhận `409 revision_conflict` và không làm mất dữ liệu.
- [x] **AC-S2-05 (Budget Gate):** Khi trần chi phí dự án đặt bằng `0`, gọi `POST /projects/{id}/script-runs` dừng ngay với mã lỗi `budget` mà không gọi adapter LLM.
