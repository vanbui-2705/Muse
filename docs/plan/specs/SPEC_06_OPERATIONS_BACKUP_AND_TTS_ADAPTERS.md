# SPEC 06 — Trung tâm Vận hành (`OP-01`), Sao lưu/Khôi phục Nhất quán, Sổ cái Chi phí và Đa Adapter `TTS` (Gate G6)

Trạng thái: **implemented (verified-runtime offline across OP-01 & TTS adapters)** · Ngày cập nhật: 2026-12-06.
Phạm vi: Hoàn thiện trọn vẹn năng lực vận hành bền vững của một nhà máy nội dung local (`OP-01` & `PR-01` nâng cao theo [09_SECURITY_COST_OPERATIONS.md](../09_SECURITY_COST_OPERATIONS.md) và [20_PROVIDER_AND_SECRET_SPEC.md](../20_PROVIDER_AND_SECRET_SPEC.md)): màn hình & API `/operations` quản lý toàn bộ lịch sử Job + Retry an toàn, sổ cái `provider_usage` (`estimated` vs `billed`), nhật ký kiểm toán bất biến `audit_events`, sao lưu nhất quán `SQLite Online Backup` kèm manifest SHA-256 media + kiểm tra khôi phục tự động (`verify-restore`), dọn rác tôn trọng active lease (`GC`), giám sát dung lượng đĩa trống trong `/health`, và bổ sung các Adapter `TTS` chính thức (`Google Cloud TTS`, `OpenAI-compatible Speech`, `Windows SAPI5` offline).
Requirements giải quyết: `OP-01`, `PR-01` (`TTS` adapters).
Nguồn quyết định liên quan: [ARCHITECTURE_V4.md](../../ARCHITECTURE_V4.md), [09_SECURITY_COST_OPERATIONS.md](../09_SECURITY_COST_OPERATIONS.md), [13_DECISIONS_AND_RISKS.md](../13_DECISIONS_AND_RISKS.md) (`ADR-04`, `ADR-08`), [20_PROVIDER_AND_SECRET_SPEC.md](../20_PROVIDER_AND_SECRET_SPEC.md).

---

## 1. Kết quả người dùng nhìn thấy được (User-Visible Outcome)

1. Tại màn hình mới **`/operations`** trên `Muse Studio`:
   - Xem sức khỏe toàn hệ thống theo thời gian thực: trạng thái `SQLite WAL`, dung lượng ổ đĩa còn trống (`disk_free_bytes`), dung lượng thư mục `storage/` đang dùng, trạng thái heartbeat của Worker và chế độ backend đang kích hoạt (`llm_backend`, `image_backend`, `tts_backend`, `youtube_backend`).
   - Xem bảng **Lịch sử Job toàn hệ thống**, lọc theo trạng thái (`failed`, `leased`, `succeeded`...), bấm **Retry Job** an toàn cho các job thất bại/bị hủy (tự động chặn retry mù đối với job `youtube_publish` đang có attempt `unknown`).
   - Xem **Sổ cái Sử dụng & Chi phí (`Usage & Cost Ledger`)** bóc tách theo từng Provider, Model và Dự án (`estimated` vs `billed`), kèm danh sách **Sự kiện Kiểm toán (`Audit Events`)** bất biến.
   - Bấm **Tạo Bản Sao Lưu Nhất Quán (`Create Snapshot Backup`)** → hệ thống dùng `sqlite3.Connection.backup()` chụp DB đang chạy WAL cùng toàn bộ file media tham chiếu kèm bảng băm `manifest_checksums.json`; bấm **Kiểm Tra Khôi Phục (`Verify Backup Integrity`)** để xác minh `PRAGMA integrity_check` và khớp 100% SHA-256 media mà không làm gián đoạn phiên làm việc; bấm **Dọn Rác An Toàn (`Run Lease-Safe GC`)** để thu hồi thư mục tạm mồ côi khi không có job đang giữ lease.
2. Trong luồng sản xuất giọng đọc (`wf-04`), hệ thống hỗ trợ cấu hình `MUSE_TTS_BACKEND` gồm:
   - `fake` (mặc định kiểm thử nhanh `0 USD`),
   - `windows_sapi` (tổng hợp giọng đọc offline thực trên Windows qua `.NET SpeechSynthesizer`, `shell=False`, `0 USD`, không cần internet),
   - `google_cloud_tts` (gọi REST API chính thức `https://texttospeech.googleapis.com/v1/text:synthesize` với giọng `vi-VN-Neural2-D` / `vi-VN-Wavenet-C`, đọc key từ `SecretStoreService("tts")`, ghi nhận số ký tự vào `provider_usage`),
   - `openai_tts` (gọi chuẩn `/v1/audio/speech` trả WAV 24kHz).

---

## 2. Hợp đồng API Đợt 6 (Base `/api/v1`)

| Endpoint | Input chính | Output chính | Guard & Quy tắc an toàn |
|---|---|---|---|
| `GET /health` *(mở rộng)* | — | `{db_ok, media_root_ok, worker_recent_heartbeat, disk_free_bytes, storage_used_bytes, llm_backend, image_backend, tts_backend, youtube_backend}` | Không lộ đường dẫn tuyệt đối nhạy cảm ngoài thông số byte. |
| `GET /operations/jobs` | Query `status?`, `limit=50` | `{jobs: [...]}` | Sắp xếp mới nhất lên đầu. |
| `POST /jobs/{job_id}/retry` | — | `200` `{job}` (đưa về `queued`, tăng `max_attempts` thêm 1 lượt) | `409` nếu job đang `queued`/`leased`/`succeeded`, hoặc là job `youtube_publish` có attempt đang `unknown`/`published` (bắt buộc dùng `reconcile`). |
| `GET /operations/usage` | — | `{total_estimated_minor, total_billed_minor, by_provider, by_project, recent_calls}` | Tiền tệ tính bằng số nguyên `minor units`. |
| `GET /operations/audit-events` | Query `limit=100` | `{events: [...]}` | Chỉ đọc; đã qua bộ lọc `SecretRedactor`. |
| `POST /operations/backups` | `{label?: string}` | `201` `{backup_id, created_at, db_bytes, media_files_count, manifest_sha256}` | Dùng `SqliteDatabase.online_backup` + kiểm tra checksum từng file media. |
| `GET /operations/backups` | — | `{backups: [...]}` | Liệt kê các bản sao lưu trong `storage/backups/`. |
| `POST /operations/backups/{backup_id}/verify` | — | `200` `{verified: bool, sqlite_integrity_ok: bool, verified_files_count: int, mismatches: [...]}` | Chặn path traversal trên `backup_id`; mở bản sao DB ở chế độ kiểm tra độc lập. |
| `POST /operations/gc` | — | `200` `{removed_temp_items, skipped_due_to_active_leases}` | Không xóa thư mục tạm của bất kỳ `job_id` nào đang `leased`. |

---

## 3. Tiêu chí nghiệm thu (`Gate G6`)

- [x] **AC-S6-01 (`OP-01` — Consistent Backup & Verify Restore):** Tạo dự án + media + render, gọi `POST /operations/backups` rồi `POST /operations/backups/{id}/verify` xác nhận `sqlite_integrity_ok == true` và khớp 100% SHA-256 của toàn bộ media đã lưu; nếu một file trong bản backup bị sửa hỏng byte, `verify` phát hiện chính xác `mismatches`.
- [x] **AC-S6-02 (`OP-01` — Safe Job Retry & Lease-Safe GC):** Job `failed` bấm `POST /jobs/{id}/retry` chạy lại thành công; nhưng job `youtube_publish` đang ở trạng thái mơ hồ `unknown` bấm `retry` bị chặn `409` (bảo vệ quy tắc chống đăng trùng). `POST /operations/gc` giữ nguyên thư mục tạm của job đang `leased` và xóa sạch file tạm mồ côi.
- [x] **AC-S6-03 (`OP-01` — Usage Ledger & Audit Redaction):** `/operations/usage` cộng đúng tổng chi phí theo provider/project; `/operations/audit-events` lưu đầy đủ chuỗi hành động duyệt/cấu hình mà không chứa chuỗi secret.
- [x] **AC-S6-04 (`PR-01` — Cloud & Local TTS Adapters):** Kiểm thử HTTP mock xác nhận `GoogleCloudTtsAdapter` và `OpenAiCompatibleTtsAdapter` chuẩn hóa lỗi `401/429/500`, giải mã audio WAV hợp lệ cho `ffprobe` đọc thời lượng và ghi nhận đúng ký tự vào `provider_usage` (không gọi mạng thật).
