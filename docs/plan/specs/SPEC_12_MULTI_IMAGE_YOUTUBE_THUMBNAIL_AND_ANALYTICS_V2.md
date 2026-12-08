# SPEC 12 — Đa Provider Sinh Ảnh (`OpenAI` / `Gemini Imagen`), Đẩy Thumbnail Tùy chỉnh lên YouTube (`thumbnails.set`) và `YouTube Analytics API v2` (Gate G12)

Trạng thái: **implemented (`verified-runtime` local, 2026-12-07)** · Ngày cập nhật: 2026-12-07.
Phạm vi: Khép kín ma trận dự phòng Provider cho mảng Hình ảnh (`PR-01` / `ADR-04`) và nâng cấp chất lượng tích hợp chính thức với YouTube (`PU-01`, `AN-01`):
1. **Đa Adapter Sinh Ảnh `9:16` (`MUSE_IMAGE_BACKEND=fake | meta | openai | gemini`):** Bổ sung `OpenAiCompatibleImageAdapter` hỗ trợ chuẩn `/v1/images/generations` (`b64_json`, khung dọc `1024x1792`, không gửi header nội bộ của Meta sang OpenAI/Google), kiểm tra chữ ký tệp ảnh hợp lệ (`PNG` / `JPEG` magic bytes) trước khi lưu vào `ManagedFileStore`.
2. **Tự động gắn Ảnh bìa `Thumbnail` khi Đăng YouTube (`thumbnails.set`):** Sau khi `transfer_resumable_bytes` trả về `external_id`, nếu bản render có `thumbnail_asset_id` (`SPEC_09`), worker tự động gọi `POST https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={external_id}` để cập nhật ảnh bìa. Nếu kênh YouTube chưa xác minh tính năng custom thumbnail (`403`), ghi nhận cảnh báo rõ ràng trong kết quả publish mà **không làm hỏng trạng thái `published` của video đã tải lên**.
3. **Đồng bộ Độ giữ chân Thực từ `YouTube Analytics API v2` (`AN-01`):** Mở rộng `fetch_owned_video_metrics` thử truy vấn `GET https://youtubeanalytics.googleapis.com/v2/reports` lấy `averageViewPercentage` khi token có quyền `yt-analytics.readonly`; nếu API trả `403`/chưa có dữ liệu mới, giữ nguyên quy tắc bất biến `availability="missing", value=None` (`missing != 0`).

---

## 1. Tiêu chí nghiệm thu (`Gate G12`)

- [x] **AC-S12-01 (Multi-Provider Image Fallback & Magic-Byte Guard):** `OpenAiCompatibleImageAdapter` (`openai` / `gemini`) sinh ảnh `b64_json` hợp lệ, không gửi `X-Meta-Data-Mode`, bắt đúng lỗi `429`/`401` và từ chối dữ liệu giả không mang magic bytes `PNG`/`JPEG` (`invalid_output`).
- [x] **AC-S12-02 (YouTube `thumbnails.set` Attachment & Non-Fatal Fallback):** Khi publish dự án có `thumbnail_asset_id`, adapter gọi `upload_custom_thumbnail` gắn kèm `external_id`; nếu `thumbnails.set` bị từ chối `403`, dự án vẫn hoàn tất `published` an toàn kèm cờ `thumbnail_uploaded=False`.
- [x] **AC-S12-03 (YouTube Analytics API v2 Retention Sync):** Khi endpoint `youtubeanalytics.googleapis.com/v2/reports` trả dữ liệu `averageViewPercentage`, snapshot lưu `availability="available"` với giá trị thực; khi bị từ chối quyền hoặc rỗng, lưu `availability="missing", value=None`.
