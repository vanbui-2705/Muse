# ADR register, risks và câu hỏi mở

Trạng thái: **validated for local implementation (`SPEC_00..07`)**. Thay đổi quyết định cần ADR mới, tác động schema/API/task và cách migrate.

| ADR | Quyết định/alternative | Trạng thái và lý do |
|---|---|---|
| ADR-01 | Một Muse repo/modular monolith; không Genfeed/Postiz/MPT runtime | Accepted baseline từ V4; ownership rõ, giảm vận hành. |
| ADR-02 | SQLite WAL + local media + one worker/render; không broker/DB phân tán | Accepted & runtime-verified (`SQLite 3.53.1`); qua contention/restart/backup tests. |
| ADR-03 | Muse `VideoManifest` + FFmpeg/ffprobe (`shell=False`); không LLM shell commands | Accepted & runtime-verified (`FFmpeg 8.1`); kiểm soát chặt timeline và đường dẫn. |
| ADR-04 | `Meta Model API` (`muse-spark-1.3`, `muse-image-1.0` ở Standard Mode) cho LLM/Image; `Google Cloud TTS` (`vi-VN-Neural2`/`WaveNet`) + `OpenAI-compatible Speech` cho Cloud TTS kèm `Windows SAPI5` / manual upload fallback | Accepted with live-budget gate (2026-12-06); domain độc lập hoàn toàn qua `MediaSynthesisPort`, dễ chuyển đổi bằng cấu hình `MUSE_TTS_BACKEND`. |
| ADR-05 | Official YouTube publish (hỗ trợ cả đăng ngay và hẹn giờ `status.publishAt` khi `privacyStatus="private"`) sau exact human approval; export `.zip` làm fallback | Accepted; ma trận lỗi/reconcile đã kiểm chứng offline, live call chờ ủy quyền riêng. |
| ADR-06 | Polling job status có backoff cho P0/P1 | Accepted (2026-12-06); đơn giản, tin cậy, tự phục hồi khi reload trình duyệt. |
| ADR-07 | `sqlite3` chuẩn + runner `.sql` đánh số (`0001..0007`); Windows Credential Manager (`SecretStorePort`) + `env` read-only lock; React + Vite + TS + Tailwind CSS | Accepted & runtime-verified (2026-12-06); gọn nhẹ, kiểm soát sát transaction ngắn và zero secret trong SQLite. |
| ADR-08 | Snapshot sao lưu nhất quán kết hợp `sqlite3.Connection.backup()` + manifest SHA-256 media cục bộ và Garbage Collection tôn trọng active lease (`SPEC_06`) | Accepted (2026-12-06); đáp ứng đầy đủ `OP-01` & `09_SECURITY_COST_OPERATIONS.md` mà không cần thêm dịch vụ lưu trữ ngoài. |

| Risk | Ảnh hưởng | Giảm thiểu / owner quyết định |
|---|---|---|
| R-01 Meta API/TTS không khả dụng, phí cao hoặc tiếng Việt kém | Chưa đóng cổng provider trả phí `AC-S3-06` | Hỗ trợ đa backend (`fake`, `windows_sapi`, `google_cloud_tts`, `openai_tts`) và upload audio thủ công; kiểm soát bằng trần ngân sách `per_project_minor` / `per_run_minor`. |
| R-02 Ví dụ kênh thiếu quyền/metadata hoặc quá ít | Skill suy đoán sai | Hỗ trợ cả nhập tay có `rights_basis` và đồng bộ `owned_api_video` qua `videos.list` (`SPEC_07`); ép hạ `confidence` khi `< 5` mẫu. |
| R-03 SQLite writer contention/crash | Job trùng hoặc mất state | Atomic claim `RETURNING`, lease fencing, startup recovery và Online Backup (`SPEC_01`, `SPEC_06`). |
| R-04 FFmpeg build/codec/license hoặc máy không đủ tài nguyên | Không render/QA đạt | Đã xác minh `FFmpeg 8.1` (`libx264`, `aac`, `libass`), khóa `BoundedSemaphore(1)` và trộn nhạc nền BGM có kiểm soát (`SPEC_03`, `SPEC_07`). |
| R-05 YouTube OAuth/quota/account/audit hạn chế | `AC-S4-04` chờ tài khoản | Kiểm tra trực tiếp hạn mức trên Google Cloud Console trước lần đăng live; luôn giữ gói Export `.zip` của `Gate G2`. |
| R-06 Timeout upload mơ hồ | Đăng trùng hoặc mất bài | Lưu `operation_key` và `session_ref` trước khi truyền byte; chuyển `publish_unknown` và đối soát `HTTP 308` trên cùng phiên (`SPEC_04`). |
| R-07 Secret/media rights/prompt injection | Rò rỉ, vi phạm quyền hoặc thao tác sai | Kho secret ngoài SQLite, `SecretRedactor`, kiểm tra magic bytes/path traversal và rào dữ liệu không tin cậy. |
| R-08 Scope creep từ P1/lịch/đa nền tảng | Phức tạp hóa kiến trúc | Giữ trọn trong modular monolith V4; chưa thêm nền tảng ngoài YouTube khi chưa có ADR mới. |

## Các thông tin cần người dùng cấp khi mở Live Gate (`AC-S3-06` & `AC-S4-04`)

1. API key thực tế trên `/settings` (hoặc `.env`) và trần ngân sách cho phép khi muốn chạy thử `Meta Model API` / `Google Cloud TTS` / `OpenAI TTS`.
2. Google Cloud OAuth `Client ID` + `Client Secret` và xác nhận video/kênh cụ thể khi muốn chạy lần upload `private` thật đầu tiên lên YouTube (`AC-S4-04`).
