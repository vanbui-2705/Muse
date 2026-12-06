# Rà soát bộ kế hoạch Muse AI V4

Trạng thái: **draft complete for review, not approved for implementation** · cập nhật 2026-12-06. Bộ `00`–`13` đã được tạo theo [CODEX_TASK](../../CODEX_TASK.md); đây là kiểm tra tài liệu, không phải runtime validation. [V4](../ARCHITECTURE_V4.md) là baseline; [V1](../ORIGINAL_PLAN_V1.md) chỉ là nguồn truy vết yêu cầu. Audit V3/MoneyPrinterTurbo ở `15`–`18` là lịch sử. Luồng kênh đầu ở [19](19_CHANNEL_FIRST_PIPELINE.md); đặc tả tích hợp Provider/Meta Model API và quản lý secret server-side ở [20](20_PROVIDER_AND_SECRET_SPEC.md); nghiên cứu & thiết kế bộ Use-Case Workflow Packs + Agent Skills ở [21](21_USECASE_SKILLS_AND_WORKFLOWS_RESEARCH.md) cùng bộ 8 workflow chi tiết tại [workflows/00_WORKFLOW_CATALOG.md](workflows/00_WORKFLOW_CATALOG.md); bộ đặc tả triển khai chi tiết theo từng lát cắt dọc (`SPEC_00` → `SPEC_05`) ở [specs/00_SPEC_OVERVIEW.md](specs/00_SPEC_OVERVIEW.md).

## Coverage và nhất quán

| Nhóm ID | Plan xử lý | Gate / trạng thái |
|---|---|---|
| CH-01, CH-02 | `01,04,05,06,08,10,12,20`, `SPEC_01` | G1: ví dụ có quyền/evidence → `ChannelSkill` approved/versioned. |
| CT-01, PR-01, QA-01 | `04`–`08`, `10`–`12`, `20`, `SPEC_02,03` | G2 technical fixture và G2 provider thật được báo riêng: topic→script approval→manifest/MP4→QA/final approval/export. |
| PU-01 | `04`–`10`, `12,13,20`, `SPEC_04` | G3 cần G2 provider + official owned-channel publish, external ID/status, unknown reconciliation; blocked tới OAuth/account validation và ủy quyền live. |
| OP-01 | `03,05,07,09,10,12,20`, `SPEC_01,03` | G1/G2: durable queue, restart, usage/cost, backup, write-only secret store. |
| RE-01, RE-02, ST-01 | `01,04,05,08,10`–`13`, `SPEC_05` | G4/P1: evidence, score, strategy/calendar. |
| AN-01, LE-01 | `01,04,05,08,10`–`13`, `SPEC_05` | G5/P1: snapshots, recommendation, human approval. |

**Tên chung:** `ChannelSkill` có bản `draft|approved|retired`; project khóa `skill_version_id`. Script/final approvals lưu exact revision/hash; đổi input liên quan hủy approval. Project states, job states và publish states định nghĩa duy nhất tại [07](07_WORKFLOW_AND_PRODUCTION.md), lặp có kiểm soát tại [05](05_DATABASE_DESIGN.md) cho DB constraint. API base `/api/v1` ở [06](06_API_CONTRACTS.md); UI ở [08](08_UI_UX_SPEC.md) dùng polling G0 đề xuất. Backlog `P0-01..15`, `P1-01..05` map gate G0..G5; estimate roadmap khớp tổng khoảng task theo phase. P0 không phụ thuộc research/analytics.

**V1 coverage:** [01](01_REQUIREMENTS_TRACEABILITY.md) phân loại capability V1 thành retained/replaced/deferred/rejected, gồm Genfeed, scheduling, notifications, hashtag, multi-platform, experiment và hạ tầng cũ. Nếu phát hiện thêm requirement nhỏ khi implement, bổ sung dòng traceability và acceptance trước khi code; không nhập stack V1 trở lại.

## Evidence đã có và chưa có

Tài liệu chính thức đã được đọc cho SQLite WAL/backup/RETURNING, FFmpeg/ffprobe/license, Meta Model API, YouTube OAuth/upload/resumable. Mức này là `verified-docs` trong [02](02_TECHNICAL_VALIDATION.md), **không** chứng minh package/version/codec, quota, account, TTS, giá, chất lượng tiếng Việt hoặc runtime trên máy đích. Chưa chạy install, API call, render benchmark hay publish. PowerShell commands trong [10](10_TEST_AND_RELEASE_PLAN.md) chỉ là đề xuất chưa chạy.

## Blocker và thứ tự giao việc tiếp theo

1. Người dùng duyệt plan hoặc nêu thay đổi về kênh A, format, nguồn ví dụ, budget và provider preference; các câu hỏi cụ thể ở [13](13_DECISIONS_AND_RISKS.md). Không cần credential để duyệt tài liệu.
2. Sau khi được giao implementation: làm `P0-01..03` validation (lệnh local hoặc live cần đúng ủy quyền), rồi `P0-04..08` kênh/skill/queue, `P0-09..13` video/review, `P0-14..15` publish. Chỉ chạy live publish sau yêu cầu rõ cho tài khoản/video.
3. Nếu G0 provider hoặc YouTube không đạt, ghi kết quả và fallback, giữ G2 export như technical gate; không gọi first end-to-end release hoàn tất.

## Checklist review

- [x] `00`–`13` có nội dung và link xuyên tài liệu.
- [x] V1 capability chính được phân loại, P1/later không bị bỏ âm thầm.
- [x] Schema/API/workflow/UI dùng cùng skill version, revision, approval và trạng thái.
- [x] Export và live publish là hai gate khác nhau; unknown upload không auto retry.
- [x] Backlog có dependency, expected files, acceptance/test và estimate dạng khoảng.
- [ ] Runtime Windows/media/SQLite/provider/YouTube được xác minh — chờ phase 0 được giao.
- [ ] Người dùng phê duyệt plan và input mở — chờ phản hồi.
