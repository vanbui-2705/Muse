# Muse AI — Autonomous Content Factory (Local-First Modular Monolith)

Triển khai theo [Architecture V4](docs/ARCHITECTURE_V4.md) và lộ trình [Channel-First Pipeline](docs/plan/19_CHANNEL_FIRST_PIPELINE.md).
Trạng thái hiện tại: **Đã hoàn thành kiểm chứng & triển khai trọn bộ `SPEC_00` → `SPEC_14` trên cả Backend/Worker (`apps/api`) và Giao diện `Muse Studio` (`apps/web`)**:
- **`SPEC_00` (`Gate G0`):** Xác minh runtime toàn bộ công cụ Windows local (`Python 3.11.15`, `SQLite 3.53.1 WAL`, `Node v22.17.1`, `FFmpeg/ffprobe 8.1`), khóa `ADR-01..08` và bảng đối chiếu Provider.
- **`SPEC_01` (`Gate G1`):** Quản lý Kênh sở hữu, trích xuất `Channel DNA` (`Observed` vs `Inferred`), duyệt phiên bản `ChannelSkill` bất biến, lưu secret một chiều (`Win32CredManSecretBackend`) & hàng đợi bền vững `SQLite WAL`.
- **`SPEC_02` (`CT-01`, `QA-01`):** Tạo `VideoProject` khóa cứng `skill_version_id`, sinh Script/Storyboard/Claims (`wf-03`), kiểm soát phiên bản `If-Match` & cổng duyệt `Script Approval`.
- **`SPEC_03` (`Gate G2` — `PR-01`, `QA-01`, `OP-01`):** Sinh/tải media từng cảnh (`wf-04`), đo thời lượng thực bằng `ffprobe`, dựng `VideoManifest v1`, chạy `FFmpeg` kết xuất MP4 `1080x1920` (`9:16` H.264/AAC + phụ đề ASS vùng an toàn, `shell=False`), QA 3 trụ cột, khóa `Final Approval` theo `render_hash` + `metadata_revision` & đóng gói Export `.zip`.
- **`SPEC_04` (`Gate G3` — `PU-01`):** Kết nối `YouTube OAuth 2.0` (CSRF `state` + `PKCE` + khóa `external_channel_id`), kiểm tra kép `Preflight Gate`, `Resumable Upload` (`wf-06`), xử lý an toàn trạng thái mơ hồ `publish_unknown` & đối soát `Reconcile` không đăng trùng bài.
- **`SPEC_05` (`Gate G4 & G5` — P1 Growth Loop):** Nghiên cứu thị trường có khử trùng lặp (`RE-01`), `Opportunity Score` giải thích được khi khuyết dữ liệu (`RE-02`), `StrategyVersion` & lịch nội dung có rollback (`ST-01`), `Analytics Snapshots` đảm bảo `missing != 0` (`AN-01`) & đề xuất học hỏi theo tầng tuổi bài đăng chỉ sinh bản nháp `ChannelSkill draft` (`LE-01`).
- **`SPEC_06` (`Gate G6` — Operations & Multi-TTS):** Trung tâm `/operations` (telemetry đĩa trống, sổ cái `provider_usage`, `audit_events`, sao lưu nhất quán `SQLite Online Backup` + verify checksum media, `Lease-Safe GC`, `Safe Job Retry`) & đa Adapter `TTS` (`Google Cloud TTS`, `OpenAI Speech`, `Windows SAPI5`).
- **`SPEC_07` (`Gate G7` — Scheduling, BGM & Channel Sync):** Hẹn giờ xuất bản YouTube (`status.publishAt`), trộn nhạc nền bản quyền (`BGM` ducking qua `FFmpeg`), đồng bộ video & chỉ số từ Kênh sở hữu (`videos.list`) và mở đủ các route `/operations`, `/research`, `/strategy`, `/calendar`, `/analytics`, `/recommendations`.
- **`SPEC_08` (`Gate G8` — Workflow Pack Studio & Offline A/B Eval):** Quản trị phiên bản thông số tinh chỉnh an toàn cho bộ `wf-01..08` (`workflow_tunable_versions`, không phơi bày raw system prompt theo `D-003`), khôi phục mặc định và chạy A/B Eval so sánh `Baseline` vs `Candidate` trên tập chủ đề mẫu tại `/workflows`.
- **`SPEC_09` (`Gate G9` — Pro Shorts Rendering & Multi-Provider LLM):** Chuyển động `Ken Burns` mượt (`zoompan`), phụ đề `.ass` `Karaoke Highlight` từng từ (`\kf`), tự động trích xuất ảnh bìa `Thumbnail 9:16` (`1080x1920` PNG, đính kèm trong gói Export `.zip`) và hỗ trợ đa LLM chính thức (`MUSE_LLM_BACKEND=fake | meta | openai | gemini`).
- **`SPEC_10` (`Gate G10` — Global Asset Library, Multi-Channel Isolation & Host Benchmark):** Thư viện `/assets` đếm chính xác `ref_count` (chặn `409 asset_in_use` khi đang dùng), cách ly chéo đa kênh (`Channel A` vs `Channel B` — `409 asset_channel_mismatch`) và kiểm thử E2E 14 bước kèm số đo benchmark thực tế trong `docs/plan/10_TEST_AND_RELEASE_PLAN.md`.
- **`SPEC_11` (`Gate G11` — Project Pipeline Hub & AI Topic/Hook Ideation):** Màn hình `/projects` theo dõi toàn trình dự án đa kênh, kết hợp `ChannelSkill` + `StrategyVersion` sinh đề xuất chủ đề & câu mở đầu 3 giây (`topic_idea_proposals`) kèm nút **1-Click Tạo Dự Án** idempotent.
- **`SPEC_12` (`Gate G12` — Multi-Provider Image, YouTube Custom Thumbnail & Analytics v2):** Hỗ trợ `MUSE_IMAGE_BACKEND=fake | meta | openai | gemini` (xác thực magic bytes PNG/JPEG), tự động gắn `thumbnails.set` lên YouTube khi publish và lấy độ giữ chân `averageViewPercentage` qua `YouTube Analytics API v2`.
- **`SPEC_13` (`Gate G13` — Operator Notifications, PowerShell Scripts & Traceability):** Cảnh báo vận hành không chặn Worker qua `Telegram Bot API` / `JSON Webhook` (secret một chiều `notify` tại `/operations`), bộ script 1 lệnh `scripts/start-muse.ps1` & `scripts/run-all-checks.ps1`, và hoàn tất truy vết `01`/`12`.
- **`SPEC_14` (`Gate G14` — Zero-Token Smart Video Editor, Long-to-Shorts Clipper & Pexels Stock B-Roll):** Màn hình `/smart-edit` + `wf-09..11` quét highlight từ phụ đề `.srt`/`.vtt` thuần Python (`0` token), tự động cắt khoảng lặng (`silencedetect` jump-cut), chuyển khung `16:9 → 9:16` nền mờ (`blur_canvas_16x9`) hoặc chia đôi màn hình (`split_top_bottom`), chuẩn hóa âm lượng `-14 LUFS` và tải tư liệu B-Roll dọc miễn phí từ `Pexels API`.

---

## 1. Cấu trúc dự án

- `apps/api/` — **Muse Core** (`FastAPI` + `Pydantic v2`), **SQLite Migrations (`0001..0009`)**, **Safe FFmpeg/ffprobe Toolchain** & **Single Python Durable Worker**.
- `apps/web/` — **Muse Studio** (`React 19` + `Vite 6` + `TypeScript` + `Tailwind CSS v4`).
- `scripts/` — Bộ script PowerShell khởi chạy 1 lệnh (`start-muse.ps1`) và kiểm tra toàn diện (`run-all-checks.ps1`).
- `tests/` — Bộ kiểm thử tự động `domain`, `integration`, `media` và `e2e` (chạy `FFmpeg 8.1` + `ffprobe` thật tạo video MP4 `9:16` kèm Ken Burns, Karaoke ASS, BGM & Thumbnail PNG, hoàn toàn offline không phát sinh phí API).
- `docs/` — Kiến trúc V4, yêu cầu sản phẩm và bộ đặc tả lát cắt dọc `docs/plan/specs/SPEC_00..13`.

---

## 2. Chạy ứng dụng trên Windows (PowerShell)

### 2.1. Khởi động Backend API (`127.0.0.1:8000`) và Worker

```powershell
# Khởi chạy nhanh cả Backend (:8000) và Giao diện Muse Studio (:5173) bằng 1 lệnh:
.\scripts\start-muse.ps1

# Hoặc chạy thủ công từng tiến trình:
.\.venv\Scripts\python.exe -m uvicorn --app-dir apps/api muse.api.app:create_default_dev_app --factory --host 127.0.0.1 --port 8000

# Hoặc tách riêng API và Worker thành 2 cửa sổ PowerShell:
# Cửa sổ 1:
$env:MUSE_EMBED_WORKER = "0"
.\.venv\Scripts\python.exe -m uvicorn --app-dir apps/api muse.api.app:create_default_dev_app --factory --host 127.0.0.1 --port 8000
# Cửa sổ 2:
$env:PYTHONPATH = "apps/api"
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

## 3. Hướng dẫn Cắm API Key & Chạy Thật Ngay trên UI (`Plug-and-Play` — Không cần sửa code hay `.env`)

Sau khi chạy `.\scripts\start-muse.ps1` và mở `http://127.0.0.1:5173/settings`:

1. **Bước 1 — Dán khóa bí mật một chiều (Mục 1 trên `/settings`):**
   - **Thẻ `LLM & Image Primary API` (`meta`):** Dán API Key của **Google Gemini** (`AIza...`), **OpenAI** (`sk-...`) hoặc **Meta Model API** rồi bấm **Lưu Secret** (khóa được cất trực tiếp vào **Windows Credential Manager**, không lưu trong SQLite và không bao giờ lộ ngược lên trình duyệt).
   - **Thẻ `Text-to-Speech` (`tts`):** Dán API Key của **Google Cloud Text-to-Speech** (nếu dùng giọng `vi-VN-Neural2-D`) hoặc **OpenAI** (nếu dùng `openai_tts`). Nếu muốn dùng giọng máy tính miễn phí `0 USD` thì chọn `windows_sapi` ở Bước 2 mà không cần key.
   - **Thẻ `YouTube Data & Analytics API` (`youtube`):** Dán **Google OAuth 2.0 Client Secret** (`GOCSPX-...`).

2. **Bước 2 — Bật Chế độ Vận hành Thực tế (Mục 3 trên `/settings`):**
   - Chọn `LLM Backend` (`gemini` / `openai` / `meta`), `Image Backend` (`gemini` / `openai` / `meta`), `TTS Backend` (`google_cloud_tts` / `openai_tts` / `windows_sapi`).
   - Nếu đăng YouTube thật: chọn `Chế độ Kênh YouTube = official`, dán **Google OAuth 2.0 Client ID** (`xxx.apps.googleusercontent.com`), và khai báo đúng **Authorized Redirect URI** trong Google Cloud Console là:
     `http://127.0.0.1:8000/api/v1/channels/oauth/callback`
   - Bấm **Kích hoạt Chế độ Chạy** → có hiệu lực nóng ngay lập tức (thanh trạng thái góc trên chuyển sang `LLM: gemini/openai...`), sau đó bấm **Kiểm tra kết nối** ở thẻ Provider để xác nhận thông suốt.

3. **Bước 3 — Kết nối OAuth Kênh YouTube Sở hữu:**
   - Vào `/channels/:id` → bấm **Kết nối YouTube OAuth** → đăng nhập Google & bấm Allow → trình duyệt tự động quay về trang Kênh với trạng thái `YouTube Connected` (hệ thống tự lưu & tự làm mới `refresh_token` ngầm mà không bao giờ ghi đè mất `Client Secret`).

---

## 4. Chạy Bộ Kiểm thử Toàn diện (`SPEC_00..13` + Plug-and-Play Acceptance)

```powershell
# Kiểm thử Domain + API + SQLite Queue + Real FFmpeg 9:16 Render + Fake YouTube Reconcile + P1 Cohort
.\.venv\Scripts\python.exe -m pytest -v

# Kiểm thử Giao diện Muse Studio (Vitest) & Build Production
Set-Location apps/web
npm run test
npm run build
```
