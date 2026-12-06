# SPEC 04 — Đăng tải Chính thức lên Kênh YouTube Sở hữu và Đối soát (Phase 3 / Gate G3)

Trạng thái: **implemented (offline OAuth + Resumable Upload + Reconcile matrix verified; live upload AC-S4-04 awaiting explicit user authorization)** · Ngày cập nhật: 2026-12-06.
Phạm vi: Triển khai chặng cuối của hành trình đầu-cuối đầu tiên (`P0-14`, `P0-15`), bao gồm kết nối OAuth 2.0 cho Kênh YouTube sở hữu A, kiểm tra tiền điều kiện chặt chẽ với `Final Approval`, tải video lên qua `YouTube Data API v3` (resumable upload), lưu mã bài đăng/đường dẫn chính thức và quy trình **đối soát (`reconciliation`)** khi gặp lỗi mạng mơ hồ để không bao giờ đăng trùng bài.
Requirements giải quyết: `PU-01`.
Nguồn quyết định liên quan: [ARCHITECTURE_V4.md](../../ARCHITECTURE_V4.md), [04_MODULE_DESIGN.md](../04_MODULE_DESIGN.md), [05_DATABASE_DESIGN.md](../05_DATABASE_DESIGN.md), [06_API_CONTRACTS.md](../06_API_CONTRACTS.md), [07_WORKFLOW_AND_PRODUCTION.md](../07_WORKFLOW_AND_PRODUCTION.md), [08_UI_UX_SPEC.md](../08_UI_UX_SPEC.md), [09_SECURITY_COST_OPERATIONS.md](../09_SECURITY_COST_OPERATIONS.md), [20_PROVIDER_AND_SECRET_SPEC.md](../20_PROVIDER_AND_SECRET_SPEC.md).
Tiền điều kiện: Đạt `Gate G2` ([SPEC_03](SPEC_03_PRODUCTION_RENDER_AND_QA.md)) và xác minh xong điều kiện tài khoản/quota YouTube ở [SPEC_00](SPEC_00_VALIDATION_AND_SPIKES.md). **Lần gọi đăng thật lên kênh bắt buộc phải có ủy quyền riêng tại thời điểm thực hiện.**
Ước lượng: **5–12 ngày công kỹ thuật**.

---

## 1. Kết quả người dùng nhìn thấy được (User-Visible Outcome)

1. Tại `/channels/:id`, người vận hành kết nối tài khoản Google/YouTube sở hữu qua luồng OAuth 2.0 phía server; hệ thống xác nhận đúng mã kênh (`external_channel_id`) của Kênh A và chuyển trạng thái kênh sang `connected` (refresh/access token cất trong `SecretStorePort`, không lộ ra trình duyệt).
2. Tại `/projects/:id/publish`, nút **Publish to YouTube** chỉ mở khóa khi dự án có `final_approval` đang `approved` khớp đúng `render_hash` của file MP4 hiện tại và `metadata_revision` hiện tại, đồng thời kiểm tra preflight xác nhận kênh đang `connected`.
3. Khi bấm **Publish**, hệ thống cấp một khóa nghiệp vụ duy nhất `operation_key` trước khi gọi mạng, thực hiện resumable upload lên YouTube, lưu lại `external_id` (YouTube Video ID) + đường dẫn xem bài và chuyển dự án sang trạng thái kết thúc `published`.
4. Nếu mạng đứt hoặc tiến trình tắt đột ngột sau khi đã bắt đầu gửi dữ liệu lên YouTube mà chưa nhận được phản hồi cuối cùng, hệ thống chuyển sang trạng thái **`publish_unknown`**, khóa chặt nút tạo lần đăng mới và hiển thị quy trình **Đối soát trạng thái (`Reconcile`)** để kiểm tra phiên upload / danh sách video của kênh trước khi cho phép bất kỳ hành động thử lại nào.

---

## 2. Phân rã Module và Cấu trúc File bổ sung

```text
apps/
  api/
    migrations/
      0004_publishing_attempts.sql
    muse/
      api/routes/{oauth.py, publishing.py}
      application/use_cases/{youtube_oauth_uc.py, publish_uc.py, reconcile_publish_uc.py}
      domains/
        publishing/{models.py, rules.py}
      infrastructure/
        providers/{youtube_adapter.py, fake_youtube_adapter.py}
      worker/handlers/{youtube_publish_handler.py, youtube_reconcile_handler.py}
  web/
    src/
      features/
        channels/YouTubeConnectCard.tsx
        publish/{PublishPage.tsx, PreflightChecklist.tsx, PublishAttemptStatusCard.tsx, ReconcileActionModal.tsx}
```

---

## 3. Dữ liệu bền vững (SQLite Migration Đợt 4)

Theo định nghĩa tại [05_DATABASE_DESIGN.md](../05_DATABASE_DESIGN.md):
- **`publish_attempts` (owner: `publishing`):**
  - `id TEXT PK`
  - `project_id TEXT FK`
  - `approval_id TEXT FK` (trỏ tới bản ghi `approvals(kind='final')`)
  - `operation_key TEXT UNIQUE` (ví dụ sinh xác định từ `(project_id, render_hash, metadata_revision, attempt_seq)` hoặc khóa idempotency nghiệp vụ)
  - `status TEXT` (`pending | uploading | unknown | published | failed | cancelled`)
  - `external_id TEXT? UNIQUE` (YouTube Video ID khi thành công)
  - `remote_url TEXT?`
  - `session_ref TEXT?` (URI phiên resumable upload để phục vụ tiếp tục/đối soát; lưu ẩn phía server, không trả nguyên chuỗi nhạy cảm ra client nếu chứa upload token)
  - `error_code TEXT?`
  - `created_at TEXT`, `updated_at TEXT`.

---

## 4. Quy tắc Nghiệp vụ, State Machine & Đối soát (`Reconciliation`)

```mermaid
stateDiagram-v2
  [*] --> pending: POST /publish (lưu operation_key trước khi gọi mạng)
  pending --> uploading: Khởi tạo phiên resumable upload thành công (lưu session_ref)
  pending --> failed: Lỗi trước khi tạo phiên (401 auth, 403 quota, file local thiếu)
  uploading --> published: Nhận HTTP 200/201 kèm YouTube video.id -> lưu external_id
  uploading --> unknown: Timeout / mất mạng / worker crash khi đã gửi bytes
  unknown --> published: Reconcile xác nhận YouTube đã tạo video (hoặc resume hoàn tất 100%)
  unknown --> failed: Reconcile có bằng chứng chắc chắn phiên hủy/hết hạn và chưa có bài trên kênh
```

### Các luật bảo vệ bắt buộc (`domains/publishing/rules.py`)
1. **Kiểm tra kép ngay trước lúc gọi API (`Just-in-Time Approval Check`):** Không chỉ kiểm tra lúc nhận HTTP request `POST /publish`, mà ngay khi Worker vừa claim job upload, Worker phải kiểm tra lại trong DB:
   - `approval_id` vẫn ở trạng thái `approved` (`kind == 'final'`).
   - File MP4 trên đĩa khớp đúng `render_hash` đã duyệt (tính lại hoặc đối chiếu metadata bất biến).
   - `project.metadata_revision` không hề thay đổi kể từ lúc duyệt.
   - `channel.external_channel_id` của dự án khớp đúng kênh của OAuth token đang dùng (chống đăng nhầm kênh).
2. **Chống đăng trùng tuyệt đối (`Zero Duplicate Upload`):**
   - Trong khi dự án đang có một `publish_attempts` ở trạng thái `pending`, `uploading`, `unknown` hoặc `published`, mọi lệnh `POST /projects/{id}/publish` mới (khác `Idempotency-Key`) đều bị chặn với `409 publish_in_progress_or_unknown` (hoặc `409 already_published`). Nếu gửi trùng cùng `Idempotency-Key`, trả lại đúng `attempt` hiện có.
3. **Quy trình Đối soát khi rơi vào `unknown` (`reconcile_publish_uc.py`):**
   - Bước 1: Nếu có `session_ref` của giao thức resumable upload ([YouTube Resumable Guide](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol)), gửi request truy vấn trạng thái byte đã nhận (`Content-Range: bytes */total`). Nếu YouTube trả `200/201` kèm object video → trích xuất `id`, cập nhật `published`. Nếu trả `308 Resume Incomplete` và `final_approval` vẫn còn hiệu lực → cho phép tiếp tục truyền phần byte còn thiếu trên **cùng phiên đó** (không gọi `videos.insert` tạo phiên mới).
   - Bước 2: Nếu phiên trả `404`/`410` hoặc không rõ, kiểm tra danh sách tải lên gần nhất của kênh sở hữu (nếu OAuth scope đã cấp quyền đọc kênh sở hữu) hoặc yêu cầu người vận hành kiểm tra trực tiếp trong YouTube Studio và xác nhận kết quả đối soát có ghi `audit_events` (`actor_id`, lý do, bằng chứng) trước khi mở khóa cho tạo `publish_attempt` mới.

---

## 5. Hợp đồng API Đợt 4 (Base `/api/v1`)

| Endpoint | Input chính | Output chính | Guard & Mã lỗi |
|---|---|---|---|
| `POST /channels/{id}/oauth/start` | `{redirect_uri_mode: "local_callback"}` | `200` `{authorization_url, state}` | Sinh `state` chống CSRF + PKCE phía server. |
| `GET /channels/{id}/oauth/callback` | `code`, `state` | Lưu token vào `SecretStorePort`, đối chiếu `external_channel_id`, redirect về UI | `400` nếu lệch `state`; `409 channel_mismatch` nếu tài khoản Google đăng nhập không sở hữu đúng kênh A đã khai báo (khi đã khóa ID kênh). |
| `POST /projects/{id}/publish` | Header `Idempotency-Key`, `{approval_id, privacy_status: "private" \| "unlisted" \| "public"}` | `202` `{attempt_id, job_id, status: "pending", status_url}` | `409` nếu `approval_id` không còn hiệu lực, kênh chưa `connected`, hoặc đang có attempt `uploading/unknown/published`. |
| `GET /projects/{id}/publish-attempts` | — | Danh sách các lần thử kèm `status`, `external_id`, `remote_url`, `reconciliation_required: bool`, `error_code` | Không bao giờ trả OAuth token hay raw `session_ref` có chứa bí mật. |
| `POST /publish-attempts/{attempt_id}/reconcile` | `{operator_resolution?: "confirmed_absent" \| "confirmed_present", external_id?}` | `202` `{job_id}` (chạy đối soát tự động qua API) hoặc `200` cập nhật theo xác nhận đối soát thủ công có audit | Chỉ hợp lệ khi `attempt.status == "unknown"`; ghi đầy đủ vào `audit_events`. |

---

## 6. Màn hình `Muse Studio` Đợt 4

1. **Thẻ kết nối trên `/channels/:id`:** Trạng thái `Local (Chưa kết nối API)` / `Connected (Kênh: <Tên kênh> - <Channel ID>)` / `Token Expired (Cần kết nối lại)`, nút kết nối/ngắt kết nối OAuth.
2. **`/projects/:id/publish`:**
   - **Bảng kiểm Preflight:** 4 đèn kiểm tra rõ ràng: (1) `Final Approval` hợp lệ đúng bản render & metadata, (2) Kênh sở hữu đã kết nối đúng tài khoản, (3) Trạng thái chế độ hiển thị (`private` mặc định khuyên dùng cho lần đăng kiểm tra đầu tiên, hoặc `unlisted`/`public` theo lựa chọn của người vận hành), (4) Không có phiên đăng treo.
   - **Thẻ trạng thái Attempt:** Hiển thị tiến trình tải lên; khi `published` hiện mã `YouTube Video ID` và link mở bài đăng; khi `unknown` hiện cảnh báo màu cam giải thích rõ *"Chưa xác nhận được YouTube đã nhận xong bài hay chưa — hệ thống đã tạm khóa nút Đăng mới để tránh trùng bài"* kèm nút **Chạy đối soát (`Reconcile`)**; luôn giữ nút **Export MP4 Package** ở bên cạnh làm đường dự phòng.

---

## 7. Kịch bản lỗi và Tiêu chí nghiệm thu (`Gate G3`)

- [x] **AC-S4-01 (`PU-01` — Chặn vượt rào Final Approval & Sai kênh):** Mọi lệnh `POST /publish` khi chưa có `final_approval`, khi metadata vừa bị sửa sau lúc duyệt, hoặc khi kênh kết nối lệch `external_channel_id` đều bị từ chối `409` trước khi mở kết nối tới YouTube.
- [x] **AC-S4-02 (`PU-01` — Fake YouTube Server Matrix):** Bộ test tích hợp tự động với server giả lập giao thức Resumable Upload của YouTube kiểm tra đủ 5 nhánh: (a) upload thành công lưu `external_id`, (b) `401` token hết hạn / bị thu hồi, (c) `403` hết quota ngày, (d) hai request `POST /publish` bắn song song chỉ tạo đúng 1 phiên upload, (e) ngắt kết nối giữa lúc truyền byte chuyển đúng sang `unknown` + `publish_unknown` và gọi `reconcile` khôi phục/xác nhận không tạo bài thứ hai.
- [x] **AC-S4-03 (Bảo mật OAuth):** Kiểm tra DB, log và payload UI xác nhận `access_token`, `refresh_token`, `client_secret` và upload session URI nhạy cảm không bị ghi lộ.
- [ ] **AC-S4-04 (`Gate G3` — Live End-to-End Release có ủy quyền riêng):** Chỉ sau khi các bài test offline `AC-S4-01..03` xanh hoàn toàn và người dùng ra lệnh cho phép rõ ràng trên kênh/video chỉ định (khuyến nghị chế độ `private`/`unlisted` cho lần kiểm tra đầu), thực hiện 1 lần đăng thật qua `YouTube Data API v3`, lưu và đối soát thành công `external_id` + link bài đăng. *(Nếu tài khoản/quota YouTube bên ngoài chưa sẵn sàng, giữ nguyên bản xuất MP4 của `Gate G2` và báo cáo rõ `G3` đang blocked bởi điều kiện tài khoản, không tự nhận đã xong E2E).*
