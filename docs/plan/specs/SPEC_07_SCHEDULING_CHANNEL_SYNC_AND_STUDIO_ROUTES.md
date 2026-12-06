# SPEC 07 — Hẹn giờ Đăng bài Chính thức (`publishAt`), Nhạc nền Bản quyền (`BGM`), Đồng bộ Kênh Sở hữu và Định tuyến Chi tiết `Muse Studio` (Gate G7)

Trạng thái: **implemented (verified-runtime offline + real local FFmpeg BGM mixing)** · Ngày cập nhật: 2026-12-06.
Phạm vi: Triển khai các hạng mục mở rộng có kiểm soát đã nêu trong [01_REQUIREMENTS_TRACEABILITY.md](../01_REQUIREMENTS_TRACEABILITY.md), [08_UI_UX_SPEC.md](../08_UI_UX_SPEC.md) và [PRODUCT_REQUIREMENTS.md](../../PRODUCT_REQUIREMENTS.md) mà vẫn giữ nguyên kiến trúc modular monolith V4:
1. **Hẹn giờ xuất bản chính thức trên YouTube (`PU-01` — `status.publishAt`)** gắn chặt với `Final Approval`.
2. **Trộn nhạc nền có bản quyền (`PR-01` — Licensed Background Music Ducking)** trong `VideoManifest v1` và `SafeFfmpegRenderer`.
3. **Đồng bộ Ví dụ mẫu & Chỉ số hiệu suất từ `YouTube Data API v3` (`videos.list`) cho Kênh Sở hữu (`CH-01`, `AN-01`)** đảm bảo `missing != 0`.
4. **Hoàn thiện đầy đủ các Route chuyên biệt trên `Muse Studio`** (`/research`, `/strategy`, `/calendar`, `/analytics`, `/recommendations`, `/operations`).

---

## 1. Quy tắc Nghiệp vụ & Kỹ thuật

### 1.1. Hẹn giờ xuất bản YouTube (`status.publishAt` — `PU-01`)
Theo tài liệu chính thức [YouTube Data API v3 — videos.insert](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert):
- Người vận hành có thể truyền trường tùy chọn `publish_at` (chuỗi thời gian chuẩn ISO-8601 UTC trong tương lai, ví dụ `2026-12-20T12:00:00Z`) khi gọi `POST /api/v1/projects/{id}/publish`.
- **Rào chắn hợp lệ bắt buộc (`validate_scheduled_publish_at`):**
  1. Nếu có `publish_at`, `privacy_status` **bắt buộc phải là `"private"`** (YouTube chỉ nhận `publishAt` trên video tải lên ở trạng thái `private`, sau đó tự động mở công khai đúng giờ hẹn). Nếu truyền `public` hoặc `unlisted` kèm `publish_at` → từ chối `422 invalid_schedule_privacy`.
  2. `publish_at` phải có múi giờ rõ ràng và nằm sau thời điểm hiện tại ít nhất 5 phút (`422 invalid_publish_at` nếu ở quá khứ).
  3. Vẫn áp dụng đầy đủ `Double Preflight Gate` (`Final Approval` khớp `render_hash` + `metadata_revision`, `operation_key` chống trùng và `Reconcile` khi `unknown`).

### 1.2. Nhạc nền có bản quyền & Tự động hạ âm lượng (`Licensed BGM Ducking` — `PR-01`)
- Người vận hành có thể tải lên tệp nhạc nền hợp lệ (`kind="audio"`, có `rights_basis` rõ ràng như `royalty_free_licensed` hoặc `youtube_audio_library`) và gắn làm `bgm_asset_id` của dự án (`PUT /api/v1/projects/{id}/bgm`).
- Khi dựng `VideoManifest v1`:
  - Nếu dự án có `bgm_asset_id`, `manifest_json` lưu khối `bgm_cue: {audio_asset_id, audio_sha256, volume_ratio: 0.14}`; `validate_manifest_integrity` kiểm tra checksum và `rights_basis` của cả file nhạc nền.
  - `SafeFfmpegRenderer` dùng bộ lọc âm thanh kiểm soát sẵn (`-filter_complex "[1:a]volume=1.0[vo];[2:a]aloop=loop=-1:size=2e+09,atrim=0:DUR,volume=0.14[bgm];[vo][bgm]amix=inputs=2:duration=first:dropout_transition=0[aout]"`) để tiếng thuyết minh luôn rõ nét, nhạc nền lặp mượt và cắt khớp đúng độ dài video, `shell=False`.
  - Đổi hoặc gỡ nhạc nền tự động chuyển `Final Approval` trước đó sang `invalidated`.

### 1.3. Đồng bộ Video & Analytics Kênh Sở hữu qua Official API (`CH-01`, `AN-01`)
- `POST /api/v1/channels/{id}/sync-owned-videos`: Khi kênh đã kết nối OAuth (`status == "connected"`), đọc danh sách video của chính kênh sở hữu qua `YouTubePublishPort.list_owned_channel_videos`, tự động nhập thành `channel_examples` với `source_type="owned_api_video"`, `rights_basis="owned_channel_api"`, bỏ qua các video đã tồn tại (`dedup`).
- `POST /api/v1/projects/{id}/sync-youtube-analytics`: Với dự án đã `published` (có `external_id`), gọi `YouTubePublishPort.fetch_owned_video_metrics` để lấy `views`, `likes`, `comments` từ `videos.list(part="statistics")`, đồng thời ghi nhận tường minh `impressions_ctr` ở trạng thái `availability="missing", value=NULL` khi chỉ dùng Data API cơ bản (tuân thủ nghiêm ngặt `missing != 0`).

### 1.4. Mở đủ các Route chuyên biệt trên `Muse Studio` (`08_UI_UX_SPEC.md`)
- Mở đầy đủ các đường dẫn trực tiếp `/research`, `/strategy`, `/calendar`, `/analytics`, `/recommendations` (hiển thị thanh tab chuyển nhanh giữa các phân khu P1) và `/operations` trên thanh điều hướng chính.

---

## 2. Tiêu chí nghiệm thu (`Gate G7`)

- [x] **AC-S7-01 (`PU-01` — Scheduled Publish Validation & Execution):** Đặt `publish_at` với `privacy_status="public"` hoặc thời điểm quá khứ bị chặn `422`; đặt `publish_at` hợp lệ ở tương lai với `privacy_status="private"` lưu đúng `publish_at` vào `publish_attempts` và truyền đúng `status.publishAt` tới YouTube adapter.
- [x] **AC-S7-02 (`PR-01` — Licensed BGM Mixing & Approval Invalidation):** Gắn nhạc nền có `rights_basis`, dựng `VideoManifest v1` và chạy `FFmpeg` thật xuất MP4 `1080x1920` đạt `ffprobe` QA (`h264/aac`); đổi nhạc nền sau khi đã `Approve Final Video` lập tức làm `final_approval` chuyển sang `invalidated`.
- [x] **AC-S7-03 (`CH-01` & `AN-01` — Owned API Sync & Missing Metrics):** Đồng bộ video kênh sở hữu hai lần liên tiếp không tạo bản ghi trùng lặp; đồng bộ chỉ số YouTube lưu đúng `views`/`likes` (`available`) và `impressions_ctr` (`missing`, `value=NULL`).
- [x] **AC-S7-04 (`UI-08` — Dedicated Studio Routes):** Các route `/operations`, `/research`, `/strategy`, `/calendar`, `/analytics`, `/recommendations` render đầy đủ, vượt qua kiểm thử `Vitest` và `tsc -b && vite build`.
