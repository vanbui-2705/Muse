# Test strategy và release gates

Trạng thái: **implemented (`verified-runtime` local cho `G0`, `G1`, `G2-technical`, `G4..G10`; `G2-provider` & `G3-live` chờ cấp API key thật, cập nhật 2026-12-07)**. Áp dụng [rule kiểm thử nghiệp vụ](../../.claude/rules/testing.md) và [requirements](../PRODUCT_REQUIREMENTS.md). Mỗi test map tới requirement ID và assertion ở biên API/domain/worker/UI; fixture khác provider live.

| Lớp | Đích kiểm tra | Fixture/cách làm |
|---|---|---|
| Domain unit | CH-02 version, CT-01 revision, QA-01 invalidation, PU-01 approval guard, budget, state transition; P1 score/missing metric | Clock/ID deterministic, table-driven valid/invalid transitions. |
| API contract | Validation, 409 stale revision/idempotency, 422 input, error envelope, secret redaction | Test client + fake provider; không dùng credential. |
| SQLite/worker integration | Migration, atomic claim, lease expiry/heartbeat, restart, retry cap/cancel, two claimers, DB busy | Temp SQLite trên local disk; crash trước/sau output commit; assertions vào DB + file. |
| Media integration | Manifest validation, managed path, timeout/cancel, 9:16 MP4 audio/subtitle timing/checksum | Licensed local fixtures, FFmpeg/ffprobe thật sau phase 0. Content nghe/đọc bằng review riêng. |
| UI interaction | Evidence, skill/script/final review, loading/error/reconnect, disabled publish, keyboard | Fake Muse API; state refetch sau reload. |
| E2E offline | Channel A → approved skill → topic → script → render → QA → export, publish adapter fake | Không gắn nhãn live provider/publish. |
| Live validation | Meta/TTS smoke và official owned YouTube upload | Tài khoản, quota/cost và explicit authorization riêng; lưu ID/status/evidence. |

## Gate theo phase

**G0:** evidence register có phiên bản/nguồn, quyền media, lựa chọn provider/chi phí và tài khoản YouTube; chưa cần gọi paid/live. **G1:** channel + evidence + approved skill, job claim/restart test đạt. **G2 technical:** topic-to-MP4 9:16 có narration/phụ đề, QA, revision approvals, export, budget/provenance bằng fixture. **G2 provider:** chứng minh topic→script/asset/voice qua provider thật đã chọn và budget, báo riêng với fixture. **G3 end-to-end:** cần cả G2 provider và một upload qua official API tới kênh sở hữu, duyệt đúng render/metadata, external ID/status/link được xác minh; unknown outcome/retry không duplicate. **G4/G5 P1:** research/score/strategy và analytics/recommendations có evidence, missing-data handling, approval/rollback.

Release bị chặn bởi lỗi mất dữ liệu, bypass approval, publish sai/trùng, secret leak, media không có quyền, job không phục hồi hoặc không thể xác minh external status. Lỗi khác cần severity, impact, workaround, người chấp nhận và lý do; không tự coi export là G3.

## Lệnh kiểm thử thực tế trên PowerShell (`verified-runtime`, 2026-12-07)

```powershell
# Toàn bộ kiểm thử Domain, API, SQLite Queue, Real FFmpeg 8.1 Render, Fake YouTube Reconcile, P1 Cohort & Full E2E 14 bước:
.\.venv\Scripts\python.exe -m pytest -v

# Kiểm thử Giao diện Muse Studio (Vitest) & Build Production TypeScript + Vite:
Set-Location apps/web
npm run test
npm run build
```

## Báo cáo Đo đạc Hiệu năng Máy Đích (`Host Benchmark` — `AC-S10-03`, `verified-runtime` 2026-12-07)

Nguồn đo: chạy trực tiếp `.\.venv\Scripts\python.exe -m pytest tests/e2e/test_spec10_full_e2e_and_benchmark.py -v -s` trên máy phát triển Windows local (không dùng mock cho `SQLite WAL` và `FFmpeg 8.1` / `ffprobe 8.1`; chỉ dùng fake adapter cho LLM/YouTube để không phát sinh phí API):

| Hạng mục / Chỉ số | Giá trị đo thực tế | Ghi chú kỹ thuật & Đầu vào |
|---|---|---|
| Hệ điều hành & Runtime | `Windows 10/11 (10.0.22631)` · `Python 3.11.15` · `SQLite 3.53.1 (WAL)` | `Node.js v22.17.1`, `FFmpeg 8.1-essentials_build` (`shell=False`) |
| Đầu vào `VideoManifest v1` | `5` cảnh (`20,000 ms` = `20.0s`), `1080x1920`, `30 fps`, H.264 + AAC | Kèm hiệu ứng `Ken Burns` (`zoompan` `slow_zoom_in` / `slow_zoom_out`), phụ đề `.ass` `Karaoke Highlight` (`\kf`) burn-in và trộn nhạc nền `BGM` (`volume=0.14`, `amix`) |
| Thời gian render `FFmpeg` + trích Thumbnail | **`7,637.9 ms` (`~7.64s`)** | Tính trọn vòng worker render `5` cảnh `9:16` + burn-in ASS + BGM + trích xuất `thumbnail.png` `1080x1920` + kiểm định `ffprobe` QA |
| Kích thước tệp đầu ra | MP4: **`746,003 bytes` (`~728.5 KB`)** · Thumbnail PNG: **`51,112 bytes` (`~49.9 KB`)** | Đạt đầy đủ `ffprobe` QA (`width=1080`, `height=1920`, `h264`, `aac`, `drift_ms <= 600`) |
| Độ trễ nhận việc nguyên tử `SQLite WAL` | **`10.66 ms`** | `JobQueueRepository.claim_next_job` với `BEGIN IMMEDIATE` + cập nhật lease |
| Tổng thời gian chạy E2E 14 bước (`SPEC_01..10`) | **`~14.10s`** (cho 5 bài test tích hợp & E2E trong đợt chạy đo) | Đi qua trọn chuỗi OAuth → Sync → DNA → Skill v1 → Strategy/Calendar → Script → BGM → Manifest → Real FFmpeg Render → Thumbnail → Final Approval → Export `.zip` → Scheduled Upload Timeout & Reconcile → Analytics & Learning Draft v2 → Online Backup & Verify |
| Cổng Live chưa chạy (`unknown`) | `AC-S3-06` (`G2-provider`) & `AC-S4-04` (`G3-live`) | Giữ nguyên trạng thái chờ người dùng cấp API key thật + xác nhận ngân sách / kênh YouTube đích |
