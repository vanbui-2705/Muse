# SPEC 11 — Trung tâm Quản lý Dự án (`/projects` Pipeline Hub) và Bộ Đề xuất Ý tưởng & Hook (`AI Topic Ideation` — Gate G11)

Trạng thái: **implemented (`verified-runtime` local, 2026-12-07)** · Ngày cập nhật: 2026-12-07.
Phạm vi: Hoàn thiện trọn vẹn yêu cầu `CT-01` (*"Ideas, titles, hooks, script, claims/evidence, storyboard, metadata"*) trong [PRODUCT_REQUIREMENTS.md](../../PRODUCT_REQUIREMENTS.md) và lấp khoảng trống điều hướng trung tâm của `Muse Studio`:
1. **Trung tâm Quản lý Dự án (`/projects` Pipeline Hub):** Màn hình tổng quan theo dõi toàn bộ `VideoProject` đa kênh theo từng giai đoạn (`draft`, `script_review`, `production`, `final_review`, `approved`, `published`), lọc theo kênh & trạng thái, xem nhanh ảnh bìa `Thumbnail 9:16`, chi phí đã tiêu (`spent_minor`) và nhảy trực tiếp vào bước đang chờ duyệt.
2. **Bộ Đề xuất Ý tưởng & Hook 3 Giây (`POST /api/v1/channels/{channel_id}/idea-proposals`):** Kết hợp `ChannelSkill` đã duyệt + trụ cột `StrategyVersion` hiện hành + các `Opportunity Findings` điểm cao của kênh để sinh `3–5` đề xuất chủ đề Shorts có cấu trúc (`title`, `hook_opening`, `content_pillar`, `rationale`, `estimated_fit_score`), lưu lịch sử vào `topic_idea_proposals` và cho phép bấm **1-Click Tạo Dự Án (`Create Project from Idea`)**.

---

## 1. Hợp đồng Dữ liệu & API (Base `/api/v1`)

1. **Bảng SQLite `topic_idea_proposals` (`0009_ideation_and_notifications.sql`):**
   - `id TEXT PK`, `channel_id TEXT FK`, `skill_version_id TEXT FK`, `strategy_version_id TEXT NULL`, `title TEXT`, `hook_opening TEXT`, `content_pillar TEXT`, `rationale TEXT`, `estimated_fit_score REAL`, `created_project_id TEXT NULL`, `created_at TEXT`.
2. **Endpoints:**
   - `POST /channels/{channel_id}/idea-proposals` (`count=3..5`, `focus_note?`) → kiểm tra ngân sách (`check_budget_preflight`), sinh danh sách đề xuất tuân thủ `forbidden_topics` & `forbidden_phrases` của `ChannelSkill`, ghi `provider_usage` và trả `{proposals: [...]}`.
   - `GET /channels/{channel_id}/idea-proposals` → liệt kê các ý tưởng đã sinh gần nhất của kênh.
   - `POST /idea-proposals/{proposal_id}/create-project` → tạo ngay `VideoProject` gắn cứng `skill_version_id` đã duyệt của kênh và liên kết `created_project_id` (idempotent nếu bấm lặp lại).

---

## 2. Tiêu chí nghiệm thu (`Gate G11`)

- [x] **AC-S11-01 (`CT-01` — Skill-Bound Topic & Hook Ideation):** Kênh chưa có `ChannelSkill` được duyệt gọi `POST /channels/{id}/idea-proposals` bị chặn `409 no_approved_skill`; khi đã duyệt `ChannelSkill`, sinh đúng `3–5` đề xuất có `hook_opening`, không vi phạm `forbidden_phrases` và ghi nhận `provider_usage`.
- [x] **AC-S11-02 (1-Click Idea-to-Project Idempotency):** `POST /idea-proposals/{id}/create-project` khởi tạo `VideoProject` đúng kênh + `skill_version_id`, và gọi lần 2 trả về đúng dự án đã tạo thay vì nhân bản dự án trùng.
- [x] **AC-S11-03 (`/projects` Pipeline Hub UI):** Màn hình `/projects` hiển thị danh sách dự án kèm bộ lọc kênh/trạng thái, chỉ báo cổng duyệt và khung sinh ý tưởng nhanh.
