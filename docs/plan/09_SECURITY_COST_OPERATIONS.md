# Bảo mật, chi phí và vận hành local

Trạng thái: **proposed**. MVP một operator trên loopback; trước public/multi-user phải có auth, CSRF/cookie policy, workspace isolation và threat model riêng. Không coi local là miễn kiểm tra secret hoặc file không tin cậy.

| Ranh giới/rủi ro | Kiểm soát dự kiến | Test/gate |
|---|---|---|
| Example/research text → prompt injection | Lưu nguồn, tách dữ liệu khỏi system instruction, validate schema, không cho model điều khiển tool/shell | Input chứa chỉ dẫn giả không đổi workflow/approval. |
| Upload/URL/path → traversal, SSRF, file độc | Allowlist MIME/size, normalize/canonicalize path, chặn symlink thoát root, hạn chế URL fetch và network destinations | Fixture traversal, symlink, oversized/malformed media. |
| Manifest → FFmpeg process | Chỉ template ID và argv kiểm soát, input managed, timeout/CPU/disk bounds, một render/lần, temp cleanup | Injection string không thành lệnh, cancel/timeout dừng process tree. |
| Provider/OAuth secrets | Server-side env/OS store hoặc encrypted at rest với key ngoài DB; không đưa vào JSON/log/browser; rotate/revoke được | Redaction test và kiểm tra response/log; backup key riêng. |
| Publish → sai kênh/trùng bài | Owned account check, final approval exact hash/revision, unique operation key, unknown reconciliation, audit event | Hai request song song và timeout không tạo hai bài. |
| Media rights/claims | `rights_basis`, provenance/license snapshot, human factual/rights QA | Thiếu quyền/source chặn final approval. |

## Budget và usage

Thiết lập trần theo run/project và provider trước request trả phí; dự toán dựa model/đơn giá đang hiệu lực, từ chối khi vượt trần. Ghi `provider_usage` với provider/model, đơn vị, quantity, estimated/billed flag, correlation ID; hiển thị tổng chi phí ước tính vs thực tế tách biệt. Retry không tự nhân ngân sách vô hạn. Giá cụ thể là `unknown` cho tới khi xác minh tài khoản và bảng giá ngày tích hợp. Manual asset/audio fallback được ghi rõ là manual.

## Logs, backup, recovery

Structured log gồm UTC time, correlation/job/project IDs, step, status, duration và error code; không log prompt đầy đủ mặc định, secret, token hoặc media binary. Audit append-only cho skill/script/final approvals, publish/cancel/reconcile. Health: DB writable, media root accessible, worker heartbeat, disk free; provider outage là degraded capability. Backup DB bằng cơ chế SQLite nhất quán và snapshot media có checksum; test restore vào thư mục sạch, mở project/preview và đối chiếu approval/publish records. Retention/cleanup theo asset reference và quyền, không xóa file đang lease. Một worker và một render; benchmark RAM/CPU/disk/render time trên máy đích trước đặt giới hạn vận hành. Nguồn backup: [SQLite Online Backup API](https://sqlite.org/backup.html).

Không thêm Docker/Redis/PostgreSQL/observability stack chỉ để dự phòng; ADR và số đo là điều kiện scale. CLI setup/test dự kiến ở [10](10_TEST_AND_RELEASE_PLAN.md), chưa chạy.
