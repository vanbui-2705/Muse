# SPEC 03 — Sản xuất Media, `VideoManifest`, Kết xuất `FFmpeg`, QA và Xuất MP4 (Phase 2B / Gate G2)

Trạng thái: **implemented (offline + real local FFmpeg 8.1 / ffprobe verified; live paid API gate AC-S3-06 pending authorization)** · Ngày cập nhật: 2026-12-06.
Phạm vi: Triển khai phần còn lại của đường sản xuất video (`P0-11`, `P0-12`, `P0-13`), từ bản script đã được duyệt ở `SPEC_02` → tạo/nhập ảnh và giọng đọc `TTS` có kiểm tra quyền & ngân sách → đo thời lượng âm thanh thực bằng `ffprobe` → khóa `VideoManifest v1` → kết xuất MP4 dọc `9:16` bằng `FFmpeg` an toàn → kiểm tra QA kỹ thuật & nội dung → chỉnh sửa cảnh/metadata → khóa **Final Approval** khớp chính xác `render_hash` + `metadata_revision` → **Export gói MP4 + Metadata** (đạt `Gate G2`).
Requirements giải quyết: `PR-01`, `QA-01`, `OP-01`.
Nguồn quyết định liên quan: [ARCHITECTURE_V4.md](../../ARCHITECTURE_V4.md), [04_MODULE_DESIGN.md](../04_MODULE_DESIGN.md), [05_DATABASE_DESIGN.md](../05_DATABASE_DESIGN.md), [06_API_CONTRACTS.md](../06_API_CONTRACTS.md), [07_WORKFLOW_AND_PRODUCTION.md](../07_WORKFLOW_AND_PRODUCTION.md), [08_UI_UX_SPEC.md](../08_UI_UX_SPEC.md), [09_SECURITY_COST_OPERATIONS.md](../09_SECURITY_COST_OPERATIONS.md), [20_PROVIDER_AND_SECRET_SPEC.md](../20_PROVIDER_AND_SECRET_SPEC.md).
Tiền điều kiện: Hoàn thành [SPEC_02](SPEC_02_SCRIPT_AND_STORYBOARD.md) và có bản `FFmpeg/ffprobe` đã xác minh ở [SPEC_00](SPEC_00_VALIDATION_AND_SPIKES.md).
Ước lượng: **10–20 ngày công kỹ thuật**.

---

## 1. Kết quả người dùng nhìn thấy được (User-Visible Outcome)

1. Sau khi bấm **Approve Script** ở `/projects/:id/script`, nút **Bắt đầu sản xuất Video** mở khóa. Người vận hành có thể chọn tự sinh ảnh theo từng cảnh (`Muse Image`), tải lên ảnh/video hợp lệ của riêng mình, hoặc tải lên file thu âm có sẵn; hệ thống sinh lời đọc `TTS` cho các cảnh cần thuyết minh.
2. Hệ thống tự đo thời lượng âm thanh từng cảnh bằng `ffprobe`, canh khớp thời gian phụ đề, tạo `VideoManifest v1` bất biến và đưa vào hàng đợi để Worker gọi `FFmpeg` ghép thành file MP4 dọc `9:16` (`1080x1920`, có tiếng và phụ đề khớp lời).
3. Tại `/projects/:id/production` và `/projects/:id/review`, người vận hành xem tiến độ từng bước (`assets → tts → manifest → render → qa`), xem trực tiếp bản preview MP4, đọc báo cáo **QA kỹ thuật** (kích thước, thời lượng, luồng tiếng, phụ đề), **QA bản quyền** (nguồn gốc từng asset) và **tổng chi phí**.
4. Nếu một cảnh chưa ưng ý, người vận hành đổi ảnh/tạo lại ảnh của riêng cảnh đó và bấm render lại mà không phải viết lại script. Nếu sửa cảnh, âm thanh, phụ đề hoặc sửa tiêu đề/mô tả (`metadata_revision`), mọi **Final Approval** trước đó tự động mất hiệu lực (`invalidated`).
5. Khi kiểm tra đạt, người vận hành bấm **Approve Final Video** (khóa chặt vào `render_hash` + `metadata_revision` hiện tại), đồng thời có thể bấm **Export gói MP4 + Metadata JSON** về máy như cổng kỹ thuật / phương án dự phòng (`Gate G2`).

---

## 2. Phân rã Module và Cấu trúc File bổ sung

```text
apps/
  api/
    migrations/
      0003_manifests_renders_and_qa.sql
    muse/
      api/routes/{production.py, review.py}
      application/use_cases/{asset_uc.py, manifest_uc.py, render_uc.py, final_approval_uc.py, export_uc.py}
      domains/
        production/{models.py, manifest_validator.py, timeline_builder.py, qa_rules.py}
      infrastructure/
        providers/{meta_image_adapter.py, tts_adapter.py, fake_media_adapters.py}
        media/{ffmpeg_runner.py, ffprobe_inspector.py, subtitle_writer.py}
      worker/handlers/{asset_generation_handler.py, render_pipeline_handler.py}
  web/
    src/
      features/
        production/{ProductionPage.tsx, SceneAssetCard.tsx, RenderProgressBar.tsx}
        review/{FinalReviewPage.tsx, VideoPreviewPlayer.tsx, QaChecklistCard.tsx, ExportPackageButton.tsx}
```

---

## 3. Dữ liệu bền vững (SQLite Migration Đợt 3)

Theo đúng định nghĩa tại [05_DATABASE_DESIGN.md](../05_DATABASE_DESIGN.md):
1. **`video_manifests` (owner: `production`):** `id TEXT PK`, `project_id TEXT FK`, `schema_version INTEGER`, `revision INTEGER`, `script_revision_id TEXT FK`, `manifest_json TEXT`, `sha256 TEXT`, `created_at TEXT` (`UNIQUE(project_id, revision)`).
2. **`video_scenes` (owner: `production`):** `id TEXT PK`, `manifest_id TEXT FK`, `sequence INTEGER`, `scene_json TEXT`, `created_at TEXT` (`UNIQUE(manifest_id, sequence)`).
3. **`render_artifacts` (owner: `production`):** `id TEXT PK`, `project_id TEXT FK`, `manifest_id TEXT FK`, `asset_id TEXT FK` (trỏ tới file MP4 trong `media_assets`), `render_hash TEXT` (`sha256` của file MP4 hoàn chỉnh), `qa_status TEXT` (`pending | passed | failed`), `created_at TEXT`.
4. **`qa_reports` (owner: `production`):** `id TEXT PK`, `render_artifact_id TEXT FK`, `technical_json TEXT`, `content_json TEXT`, `rights_json TEXT`, `status TEXT` (`pending | passed | failed`), `created_at TEXT`.
5. **Mở rộng quy tắc bảng `approvals`:** khi `kind = 'final'` bắt buộc có đủ `render_artifact_id`, `render_hash` và `metadata_revision`.

### Cấu trúc `VideoManifest v1` (`manifest_json`)

```json
{
  "schema_version": 1,
  "project_id": "pr_01",
  "skill_version_id": "skill_01_v1",
  "script_revision_id": "sr_02",
  "template_id": "shorts_kenburns_clean_v1",
  "output_spec": {
    "container": "mp4",
    "width": 1080,
    "height": 1920,
    "fps": 30,
    "video_codec": "libx264",
    "audio_codec": "aac",
    "max_duration_ms": 90000
  },
  "scenes": [
    {
      "sequence": 1,
      "start_ms": 0,
      "duration_ms": 4120,
      "visual_asset_id": "ast_img_01",
      "visual_sha256": "a1b2...",
      "motion_preset": "slow_zoom_in"
    }
  ],
  "audio_cues": [
    {
      "sequence": 1,
      "start_ms": 0,
      "duration_ms": 4120,
      "audio_asset_id": "ast_tts_01",
      "audio_sha256": "c3d4..."
    }
  ],
  "subtitle_cues": [
    {
      "index": 1,
      "start_ms": 0,
      "end_ms": 4120,
      "text": "Bạn có biết vì sao lương tăng nhưng cuối tháng vẫn hết tiền?"
    }
  ]
}
```

---

## 4. Quy tắc An toàn Sản xuất, `FFmpeg` và QA

### 4.1. Luật dựng Timeline & Kiểm tra `VideoManifest` (`manifest_validator.py`)
1. **Timing lấy từ âm thanh thực:** Không dùng con số ước lượng của LLM để cắt video. Sau khi có file audio từng cảnh, `ffprobe_inspector` đọc `duration_ms` thực tế → `timeline_builder` xếp nối tiếp các cảnh (`start_ms` cảnh sau bằng điểm kết thúc cảnh trước, không âm, không chồng lấp sai quy tắc) và xuất file phụ đề `.ass`/`.srt` vào thư mục làm việc quản lý.
2. **Kiểm tra đường dẫn và quyền trước khi render:** Mọi `visual_asset_id` và `audio_asset_id` phải tồn tại trong `media_assets`, có `relative_path` chuẩn hóa nằm gọn bên trong thư mục gốc `storage/` (chặn tuyệt đối `..`, đường dẫn tuyệt đối hoặc symlink nhảy ra ngoài root), khớp `sha256`, tổng kích thước/thời lượng nằm trong ngưỡng cho phép (`max_duration_ms`, `max_asset_bytes`), và có `rights_basis` hợp lệ.
3. **`template_id` nằm trong allowlist cứng:** Chỉ chấp nhận các mẫu hiệu ứng/bố cục do code của Muse định nghĩa sẵn (`shorts_kenburns_clean_v1`, `shorts_static_clean_v1`...).

### 4.2. Luật chạy tiến trình con `FFmpeg` (`ffmpeg_runner.py`)
- **Tuyệt đối không dùng `shell=True`** hay ghép chuỗi lệnh từ dữ liệu ngoài; truyền mảng `list[str]` trực tiếp vào `subprocess.run` / `asyncio.create_subprocess_exec`.
- **Giới hạn tài nguyên & 1 Render đồng thời:** Worker giữ khóa chỉ chạy **1 tiến trình render tại một thời điểm** ([ARCHITECTURE_V4.md](../../ARCHITECTURE_V4.md)). Mỗi tiến trình `FFmpeg` có `timeout` cứng; nếu hết giờ hoặc người dùng bấm `POST /jobs/{id}/cancel`, worker giết toàn bộ cây tiến trình con (`process tree`) và dọn thư mục tạm của lần chạy đó.
- **Ghi file nguyên tử (Atomic Output Commit):** `FFmpeg` ghi ra `storage/tmp/{job_id}/output.mp4` → chạy `ffprobe` kiểm tra file đọc được → tính `sha256` → đổi tên nguyên tử sang `storage/renders/{project_id}/{artifact_id}.mp4` → sau cùng mới commit `media_assets`, `render_artifacts` và `qa_reports` trong một transaction SQLite ngắn.

### 4.3. Kiểm tra QA hai tầng & Hủy hiệu lực duyệt cuối (`qa_rules.py`)
1. **QA Kỹ thuật tự động (`ffprobe`):** Khẳng định file MP4 có luồng video đúng `1080x1920` (`9:16`), có luồng audio không rỗng, tổng thời lượng lệch không quá dung sai nhỏ (ví dụ `±200ms`) so với tổng `duration_ms` của `VideoManifest`, không lỗi giải mã đầu-cuối. Nếu trượt bất kỳ điều kiện nào → `qa_status = "failed"`, chặn không cho duyệt cuối.
2. **QA Bản quyền & Nội dung (Hỗ trợ con người duyệt):** Bảng tổng hợp tất cả asset tham gia bản render có đủ `rights_basis` + `provenance`, tổng chi phí dự án nằm trong ngân sách, và danh sách checklist để người vận hành nghe/xem trực tiếp trên trình phát (xác nhận tiếng nghe rõ, phụ đề không tràn lề, nội dung đúng sự thật).
3. **Final Approval & Invalidation:**
   - `POST /projects/{id}/final-approval` yêu cầu `qa_status == "passed"`, `render_artifact_id` là bản render hiện hành, và người duyệt gửi kèm `expected_render_hash` + `expected_metadata_revision`.
   - Bất kỳ thao tác tạo `manifest` mới, render bản mới, sửa script hoặc tạo `metadata_revisions` mới đều tự động chuyển `approvals(kind='final')` đang `approved` sang `invalidated` và đưa `project.status` về lại `final_review` (hoặc `script_review`).

---

## 5. Hợp đồng API Đợt 3 (Base `/api/v1`)

| Endpoint | Input chính | Output chính | Guard & Mã lỗi |
|---|---|---|---|
| `POST /projects/{id}/assets` | `multipart/form-data`: `file`, `kind` (`image\|video\|audio`), `rights_basis`, `source_note` | `201` `{asset_id, kind, sha256, size_bytes, mime, duration_ms?}` | Kiểm tra magic bytes, MIME allowlist, giới hạn dung lượng, bắt buộc khai báo `rights_basis`; không trả đường dẫn tuyệt đối trên ổ cứng. |
| `POST /projects/{id}/manifests` | Header `If-Match`, `{scene_overrides?, template_id?}` hoặc yêu cầu dựng tự động từ script đã duyệt | `202` `{job_id}` (nếu cần gọi `Muse Image` / `TTS` trước khi chốt manifest) hoặc `201` `{manifest_id, revision, sha256}` | Chặn `409 script_not_approved` nếu bản script hiện hành chưa được duyệt; kiểm tra Budget Gate trước khi sinh ảnh/TTS. |
| `POST /projects/{id}/renders` | Header `Idempotency-Key`, `{manifest_id}` | `202` `{job_id, status: "queued", status_url}` | Kiểm tra `manifest_id` hợp lệ thuộc project và script tương ứng còn hiệu lực duyệt. |
| `GET /projects/{id}/artifacts/{artifact_id}/stream` | — | Stream MP4 (`video/mp4`, hỗ trợ HTTP Range cho trình phát preview) | Chỉ phục vụ tệp nằm trong bảng `render_artifacts` của project đó. |
| `POST /projects/{id}/final-approval` | `{render_artifact_id, render_hash, metadata_revision, decision: "approve" \| "reject", qa_confirmed: true}` | `200` `{approval_id, status: "approved", render_hash, metadata_revision, decided_at}` | `409` nếu `qa_status != "passed"`, lệch `render_hash`, lệch `metadata_revision`, hoặc thiếu `rights_basis` của bất kỳ asset nào. |
| `POST /projects/{id}/export` | `{render_artifact_id}` | `200` tải về gói xuất bản hoặc ghi ra thư mục export được quản lý gồm `{video.mp4, metadata.json, provenance.json}` | Yêu cầu artifact đã qua QA kỹ thuật (cho phép xuất làm bản lưu/fallback ngay cả khi chưa kết nối YouTube). |

---

## 6. Màn hình `Muse Studio` Đợt 3

1. **`/projects/:id/production`:**
   - Lưới từng cảnh (`Scene 1..N`) hiển thị lời thoại đã khóa, ảnh xem trước (nút `Tạo lại ảnh cảnh này` / `Tải ảnh của tôi`), trình nghe thử đoạn voice `TTS` của cảnh và nguồn bản quyền từng tệp.
   - Thanh trạng thái pipeline chạy nền (`Sinh ảnh → Sinh giọng đọc → Khóa Manifest → Kết xuất FFmpeg → Kiểm tra QA`) có nút `Hủy lần chạy`.
2. **`/projects/:id/review`:**
   - Khung phát video dọc `9:16` phát đúng file artifact kèm mã băm rút gọn `render_hash` và số phiên bản `Metadata Revision #m`.
   - Thẻ **Báo cáo QA 3 cột**: Kỹ thuật (`1080x1920`, FPS, thời lượng, luồng tiếng) · Bản quyền & Nguồn gốc · Chi phí thực tế vs Ngân sách.
   - Khung chỉnh nhanh `Title / Description / Hashtags` (có cảnh báo rõ: lưu metadata mới sẽ yêu cầu bấm duyệt lại Final Approval).
   - Hai nút hành động tách biệt rõ ý nghĩa: **Approve Final Video** (mở khóa bước đăng YouTube ở `SPEC_04`) và **Export MP4 Package** (tải về máy local — hiển thị rõ đây là bản xuất cục bộ, chưa đăng lên kênh).

---

## 7. Kịch bản lỗi và Tiêu chí nghiệm thu (`Gate G2`)

- [x] **AC-S3-01 (`PR-01` — Chặn vượt rào Script Approval):** Gọi tạo media tốn phí hoặc gọi `POST /renders` khi `script_approval` chưa có hoặc đã `invalidated` đều bị từ chối `409`.
- [x] **AC-S3-02 (Bảo mật Đường dẫn & `FFmpeg` Argv):** Truyền thử tên file/tham số chứa `..\..\.env` hoặc chuỗi `; calc.exe` vào metadata/caption → `manifest_validator` chặn đường dẫn thoát root, còn `ffmpeg_runner` coi text thuần là dữ liệu phụ đề, tuyệt đối không thực thi lệnh hệ thống.
- [x] **AC-S3-03 (`PR-01` — `Gate G2 Technical` bằng Fixture Offline):** Với bộ ảnh + file giọng đọc tiếng Việt mẫu có bản quyền local, hệ thống dựng `VideoManifest v1`, chạy `FFmpeg` thật trên máy Windows tạo ra MP4 `1080x1920`, `ffprobe` xác nhận có luồng hình + tiếng + đúng thời lượng, phụ đề hiện đúng mốc cảnh và gói Export tải về mở xem/nghe bình thường.
- [x] **AC-S3-04 (`OP-01` — Timeout, Cancel & Dọn dẹp):** Giả lập tiến trình render treo hoặc bấm `Cancel` khi đang chạy → tiến trình con `FFmpeg` bị dừng sạch, file tạm trong `storage/tmp/` được dọn, không xuất hiện bản ghi `render_artifacts` hỏng trong DB; retry lại cảnh đơn lẻ không làm sinh lại toàn bộ các cảnh khác không đổi.
- [x] **AC-S3-05 (`QA-01` — Hủy hiệu lực Final Approval):** Sau khi `final_approval` đạt `approved`, sửa `metadata_revision` (đổi tiêu đề) hoặc đổi ảnh 1 cảnh → trạng thái `final_approval` lập tức về `invalidated`.
- [ ] **AC-S3-06 (`Gate G2 Provider` — Báo cáo riêng khi có phép):** Sau khi người dùng cấp quyền và ngân sách, chạy trọn luồng từ 1 `topic` thật qua `Meta Model API` + provider `TTS` đã chọn ra đến file MP4 đạt QA; ghi nhận đầy đủ chi phí vào `provider_usage` và báo cáo tách biệt với `AC-S3-03`.
