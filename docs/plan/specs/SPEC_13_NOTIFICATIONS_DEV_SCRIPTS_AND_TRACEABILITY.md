# SPEC 13 — Cảnh báo Vận hành qua `Webhook` / `Telegram Bot` (`OP-01`), Script Khởi động Nhanh PowerShell và Đóng Toàn bộ Truy vết Kế hoạch (Gate G13)

Trạng thái: **implemented (`verified-runtime` local, 2026-12-07)** · Ngày cập nhật: 2026-12-07.
Phạm vi: Hiện thực hóa hạng mục cảnh báo vận hành từ xa trong [01_REQUIREMENTS_TRACEABILITY.md](../01_REQUIREMENTS_TRACEABILITY.md) (`Notifications Telegram/Zalo / Webhook -> OP-01`), đóng gói bộ script vận hành 1 lệnh cho Windows PowerShell và đồng bộ toàn bộ tài liệu kế hoạch sang trạng thái thực thi:
1. **Dịch vụ Cảnh báo Vận hành (`NotificationService` — `Telegram Bot` & `Generic Webhook`):**
   - Lưu cấu hình bật/tắt, kênh nhận (`webhook` hoặc `telegram`), `telegram_chat_id` và danh sách sự kiện đăng ký (`script_review_ready`, `final_review_ready`, `publish_completed`, `publish_unknown_alert`, `job_failed`) trong `app_settings`; URL Webhook có chứa token hoặc `Telegram Bot Token` được cất một chiều an toàn trong `SecretStoreService` (`provider="notify"`, không bao giờ trả ngược ra API/UI/log).
   - Thực thi gửi thông báo bất đồng bộ an toàn (`timeout=5.0s`, bắt trọn mọi ngoại lệ mạng để **không bao giờ làm gãy tiến trình Worker**), lưu nhật ký gửi gần nhất vào bảng `notification_deliveries`.
2. **Bộ Script Khởi động & Kiểm tra Nhanh trên Windows (`scripts/`):**
   - `scripts/start-muse.ps1`: Kiểm tra sẵn sàng `.venv`, `FFmpeg`, khởi chạy đồng thời `Muse Core + Embedded Worker` (`127.0.0.1:8000`) và `Muse Studio` (`127.0.0.1:5173`).
   - `scripts/run-all-checks.ps1`: Chạy trọn bộ `pytest`, `vitest` và `npm run build` bằng 1 lệnh duy nhất.
3. **Đồng bộ Truy vết Kế hoạch (`01_REQUIREMENTS_TRACEABILITY.md`, `12_TASK_BACKLOG.md`):** Cập nhật đầy đủ ánh xạ mã nguồn & bài test nghiệm thu thực tế cho toàn bộ `P0-01..15`, `P1-01..05` và `SPEC_00..13`.

---

## 1. Tiêu chí nghiệm thu (`Gate G13`)

- [x] **AC-S13-01 (Write-Only Notification Secret & Safe Dispatch):** Lưu `notify` secret một chiều qua `/api/v1/settings/providers/notify/credentials`, bật thông báo `Telegram` / `Webhook` tại `/api/v1/operations/notifications/settings`, gửi thử `POST /api/v1/operations/notifications/test` thành công và che kín hoàn toàn token trong `notification_deliveries` lẫn log.
- [x] **AC-S13-02 (Non-Blocking Worker Milestone Alerts):** Khi `WorkerEngine` hoàn tất render (`final_review_ready`) hoặc rơi vào trạng thái `publish_unknown` (`publish_unknown_alert`), sự kiện được ghi vào `notification_deliveries`; kể cả khi máy chủ Webhook trả lỗi `500`/timeout, job chính trong SQLite vẫn hoàn tất đúng trạng thái mà không bị crash.
- [x] **AC-S13-03 (Operations Notification UI & Traceability Sync):** Màn hình `/operations` cho phép cấu hình sự kiện thông báo & bấm gửi thử; `01_REQUIREMENTS_TRACEABILITY.md` và `12_TASK_BACKLOG.md` phản ánh chính xác trạng thái `implemented` của dự án.
