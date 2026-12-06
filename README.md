# Muse AI — Autonomous Content Factory (Local-First Modular Monolith)

Triển khai theo [Architecture V4](docs/ARCHITECTURE_V4.md) và lộ trình [Channel-First Pipeline](docs/plan/19_CHANNEL_FIRST_PIPELINE.md).
Trạng thái hiện tại: **Đã hoàn thành kiểm chứng & triển khai trọn bộ `SPEC_00` → `SPEC_07` trên cả Backend/Worker (`apps/api`) và Giao diện `Muse Studio` (`apps/web`)**:
- **`SPEC_00` (`Gate G0`):** Xác minh runtime toàn bộ công cụ Windows local (`Python 3.11.15`, `SQLite 3.53.1 WAL`, `Node v22.17.1`, `FFmpeg/ffprobe 8.1`), khóa `ADR-01..08` và bảng đối chiếu Provider.
- **`SPEC_01` (`Gate G1`):** Quản lý Kênh sở hữu, trích xuất `Channel DNA` (`Observed` vs `Inferred`), duyệt phiên bản `ChannelSkill` bất biến, lưu secret một chiều (`Win32CredManSecretBackend`) & hàng đợi bền vững `SQLite WAL`.
- **`SPEC_02` (`CT-01`, `QA-01`):** Tạo `VideoProject` khóa cứng `skill_version_id`, sinh Script/Storyboard/Claims (`wf-03`), kiểm soát phiên bản `If-Match` & cổng duyệt `Script Approval`.
- **`SPEC_03` (`Gate G2` — `PR-01`, `QA-01`, `OP-01`):** Sinh/tải media từng cảnh (`wf-04`), đo thời lượng thực bằng `ffprobe`, dựng `VideoManifest v1`, chạy `FFmpeg` kết xuất MP4 `1080x1920` (`9:16` H.264/AAC + phụ đề ASS vùng an toàn, `shell=False`), QA 3 trụ cột, khóa `Final Approval` theo `render_hash` + `metadata_revision` & đóng gói Export `.zip`.
- **`SPEC_04` (`Gate G3` — `PU-01`):** Kết nối `YouTube OAuth 2.0` (CSRF `state` + `PKCE` + khóa `external_channel_id`), kiểm tra kép `Preflight Gate`, `Resumable Upload` (`wf-06`), xử lý an toàn trạng thái mơ hồ `publish_unknown` & đối soát `Reconcile` không đăng trùng bài.
- **`SPEC_05` (`Gate G4 & G5` — P1 Growth Loop):** Nghiên cứu thị trường có khử trùng lặp (`RE-01`), `Opportunity Score` giải thích được khi khuyết dữ liệu (`RE-02`), `StrategyVersion` & lịch nội dung có rollback (`ST-01`), `Analytics Snapshots` đảm bảo `missing != 0` (`AN-01`) & đề xuất học hỏi theo tầng tuổi bài đăng chỉ sinh bản nháp `ChannelSkill draft` (`LE-01`).
- **`SPEC_06` (`Gate G6` — Operations & Multi-TTS):** Trung tâm `/operations` (telemetry đĩa trống, sổ cái `provider_usage`, `audit_events`, sao lưu nhất quán `SQLite Online Backup` + verify checksum media, `Lease-Safe GC`, `Safe Job Retry`) & đa Adapter `TTS` (`Google Cloud TTS`, `OpenAI Speech`, `Windows SAPI5`).
- **`SPEC_07` (`Gate G7` — Scheduling, BGM & Channel Sync):** Hẹn giờ xuất bản YouTube (`status.publishAt`), trộn nhạc nền bản quyền (`BGM` ducking qua `FFmpeg`), đồng bộ video & chỉ số từ Kênh sở hữu (`videos.list`) và mở đủ các route `/operations`, `/research`, `/strategy`, `/calendar`, `/analytics`, `/recommendations`.

---

## 1. Cấu trúc dự án

- `apps/api/` — **Muse Core** (`FastAPI` + `Pydantic v2`), **SQLite Migrations (`0001..0006`)**, **Safe FFmpeg/ffprobe Toolchain** & **Single Python Durable Worker**.
- `apps/web/` — **Muse Studio** (`React 19` + `Vite 6` + `TypeScript` + `Tailwind CSS v4`).
- `tests/` — Bộ kiểm thử tự động `domain`, `integration` và `media` (chạy `FFmpeg 8.1` + `ffprobe` thật tạo video MP4 `9:16`, hoàn toàn offline không phát sinh phí API).
- `docs/` — Kiến trúc V4, yêu cầu sản phẩm và bộ đặc tả lát cắt dọc `docs/plan/specs/SPEC_00..05`.

---

## 2. Chạy ứng dụng trên Windows (PowerShell)

### 2.1. Khởi động Backend API (`127.0.0.1:8000`) và Worker

```powershell
# Chế độ tiện lợi (tự chạy kèm vòng lặp SQLite Worker trong tiến trình):
.\.venv\Scripts\python.exe -m uvicorn muse.api.app:create_default_dev_app --factory --host 127.0.0.1 --port 8000

# Hoặc tách riêng API và Worker thành 2 cửa sổ PowerShell:
# Cửa sổ 1:
$env:MUSE_EMBED_WORKER = "0"
.\.venv\Scripts\python.exe -m uvicorn muse.api.app:create_default_dev_app --factory --host 127.0.0.1 --port 8000
# Cửa sổ 2:
.\.venv\Scripts\python.exe -m muse.worker.runner
```

### 2.2. Khởi động Giao diện `Muse Studio` (`127.0.0.1:5173`)

```powershell
Set-Location apps/web
npm run dev
```

Mở trình duyệt tại `http://127.0.0.1:5173` để đi trọn quy trình:
1. `/settings` — Kiểm tra trạng thái Provider, lưu API key write-only và cấu hình ngân sách.
2. `/channels` → `/channels/:id` — Tạo Kênh A, nhập ví dụ mẫu hợp lệ, kết nối YouTube OAuth, chạy phân tích `Channel DNA` và duyệt `ChannelSkill v1`.
3. `/projects/new` → `/projects/:id/script` — Tạo dự án, sinh & duyệt `Script Revision`.
4. `/projects/:id/production` → `/projects/:id/review` — Tổng hợp ảnh/TTS (`wf-04`), render MP4 `9:16` bằng `FFmpeg` (`wf-05`), xem preview, đọc báo cáo QA, bấm `Approve Final Video` hoặc tải gói `.zip` (`Gate G2`).
5. `/projects/:id/publish` — Kiểm tra 4 đèn `Preflight`, đăng `Resumable Upload` lên YouTube hoặc chạy `Reconcile` nếu mất mạng giữa chừng.
6. `/intelligence` — Vòng lặp P1: Chấm `Opportunity Score`, lập `StrategyVersion` & lịch đăng, theo dõi `Analytics Snapshots` (`missing != 0`) và tạo bản nháp `ChannelSkill` mới từ đề xuất học hỏi.

---

## 3. Chạy Bộ Kiểm thử Toàn diện (`SPEC_01..05`)

```powershell
# Kiểm thử Domain + API + SQLite Queue + Real FFmpeg 9:16 Render + Fake YouTube Reconcile + P1 Cohort
.\.venv\Scripts\python.exe -m pytest -v

# Kiểm thử Giao diện Muse Studio (Vitest) & Build Production
Set-Location apps/web
npm run test
npm run build
```
