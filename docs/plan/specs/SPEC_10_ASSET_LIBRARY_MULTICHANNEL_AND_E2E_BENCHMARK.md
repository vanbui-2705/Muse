# SPEC 10 — Thư viện Media Toàn cục (`Asset Library`), Cách ly Đa Kênh (`Multi-Channel Isolation`) và Kiểm thử E2E + Đo đạc Hiệu năng Máy Đích (Gate G10)

Trạng thái: **implemented (`verified-runtime` local, 2026-12-07)** · Ngày cập nhật: 2026-12-07.
Phạm vi: Hoàn tất các hạng mục quản trị tài nguyên và kiểm thử đầu-cuối cuối cùng trong [PRODUCT_REQUIREMENTS.md](../../PRODUCT_REQUIREMENTS.md) (`OP-01: asset library`, `CH-01: multi-channel extensibility`) và [10_TEST_AND_RELEASE_PLAN.md](../10_TEST_AND_RELEASE_PLAN.md) (`E2E offline` + `Host Benchmark`):
1. **Thư viện Media Toàn cục (`/assets` & `/api/v1/assets`):** Liệt kê, lọc theo kênh/dự án/loại tệp, kiểm tra số lượng tham chiếu thực tế (`ref_count` từ `scene_media_bindings`, `video_manifests`, `render_artifacts`, `video_projects.bgm_asset_id`) và cho phép xóa an toàn các asset không còn tham chiếu (`DELETE /api/v1/assets/{asset_id}`, chặn `409 asset_in_use` nếu đang được dùng).
2. **Cách ly Đa Kênh Chặt chẽ (`Channel A` vs `Channel B`):** Rào chắn ngăn gắn nhầm asset hoặc `ChannelSkill` của Kênh A sang dự án của Kênh B (`409 asset_channel_mismatch`), kèm bộ lọc Kênh nhanh trên `Muse Studio`.
3. **Bộ Kiểm thử E2E Toàn trình & Báo cáo Benchmark Thực đo (`tests/e2e/` & `10_TEST_AND_RELEASE_PLAN.md`):** Chạy xuyên suốt một mạch từ tạo Kênh → DNA → Duyệt Skill → Lập lịch Chiến lược → Tạo Project → Script → Render `FFmpeg` (Ken Burns + Karaoke + BGM + Thumbnail) → Duyệt cuối → Export `.zip` → Đăng hẹn giờ YouTube → Timeout → Reconcile → Đồng bộ Analytics → Học hỏi tạo Skill Draft v2 → Backup & Verify; ghi lại số đo thời gian render, độ trễ claim SQLite và dung lượng tệp thực tế vào `10_TEST_AND_RELEASE_PLAN.md`.

---

## 1. Hợp đồng API Đợt 10 (Base `/api/v1`)

| Endpoint | Input chính | Output chính | Guard & Quy tắc an toàn |
|---|---|---|---|
| `GET /assets` | Query `channel_id?`, `project_id?`, `kind?`, `limit=100` | `{assets: [{..., ref_count, deletable: bool}]}` | Trả kèm `ref_count` chính xác để UI khóa nút xóa với asset đang dùng. |
| `DELETE /assets/{asset_id}` | — | `200` `{deleted_asset_id, freed_bytes}` | `409 asset_in_use` nếu asset đang được tham chiếu bởi bất kỳ binding, manifest, BGM hay render artifact nào; ghi `audit_events`. |

---

## 2. Tiêu chí nghiệm thu (`Gate G10`)

- [x] **AC-S10-01 (`OP-01` — Asset Library & Reference-Safe Delete):** Asset đang nằm trong `VideoManifest` hoặc `render_artifacts` gọi `DELETE /assets/{id}` bị chặn `409 asset_in_use`; asset tải lên nháp chưa gắn manifest xóa thành công cả dòng DB lẫn tệp vật lý và ghi `audit_events`.
- [x] **AC-S10-02 (`CH-01` — Strict Multi-Channel Isolation):** Dự án thuộc `Channel B` không thể dùng `ChannelSkill` của `Channel A` và không thể gắn `bgm_asset_id` thuộc dự án của `Channel A` (`409`).
- [x] **AC-S10-03 (`E2E & Benchmark`):** Bài test `tests/e2e/test_spec10_full_e2e_and_benchmark.py` chạy xanh toàn trình 14 bước trên máy Windows đích, và các con số thực đo (thời gian render, kích thước MP4/Thumbnail, độ trễ claim job) được cập nhật trung thực vào [10_TEST_AND_RELEASE_PLAN.md](../10_TEST_AND_RELEASE_PLAN.md).
