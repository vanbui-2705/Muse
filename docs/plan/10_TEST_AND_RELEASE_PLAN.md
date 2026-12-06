# Test strategy và release gates

Trạng thái: **proposed, chưa chạy**. Áp dụng [rule kiểm thử nghiệp vụ](../../.claude/rules/testing.md) và [requirements](../PRODUCT_REQUIREMENTS.md). Mỗi test map tới requirement ID và assertion ở biên API/domain/worker/UI; fixture khác provider live. Không báo coverage %, RAM, thời gian render hoặc pass rate khi chưa đo.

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

## Lệnh dự kiến cho PowerShell — chưa chạy

```powershell
# Chỉ sau khi implementation được giao và môi trường đã thiết lập:
python -m pytest tests/domain tests/integration
python -m pytest tests/media
npm --prefix apps/web run test
npm --prefix apps/web run build
ffmpeg -version
ffprobe -version
```

Tên script và thư mục test là **đề xuất**, phải cập nhật theo repo thật. Không chạy install, paid API hoặc live publish trong planning. Benchmark sau code trên máy đích: ghi OS/CPU/RAM/FFmpeg build/input/command, peak RAM/CPU, disk, render duration và DB contention; kết quả là số đo, không là cam kết trước.
