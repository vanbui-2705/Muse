# Muse Studio — UI/UX theo hành trình đầu tiên

Trạng thái: **proposed**. React/Vite/TypeScript, responsive desktop-first cho một operator local. Component library chọn sau validation accessibility/license. Browser chỉ gọi Muse API; không có provider key hoặc YouTube token trong bundle. Route là đề xuất, chưa tạo.

| Route / màn hình | Việc người dùng làm | Dữ liệu và trạng thái phải hiện |
|---|---|---|
| `/channels` và `/channels/:id` | Tạo/chọn kênh sở hữu, sửa mục tiêu/ngôn ngữ; nhập ví dụ | Tên/account connection status, nguồn/quyền/ngày của từng ví dụ; empty và invalid import. |
| `/channels/:id/analysis` | Chạy/xem Channel DNA | Quan sát vs suy luận, evidence links, confidence/unknown, job progress/error/cancel. |
| `/channels/:id/skills/:version` | Đọc/sửa/duyệt `ChannelSkill` | Version/status, diff với version trước, rules và evidence từng phần; cảnh báo draft chưa dùng tạo video. |
| `/projects/new`, `/projects/:id/script` | Nhập topic, tạo/sửa script/storyboard, duyệt revision | Skill version cố định, claims/sources, scene order, usage/cost estimate, revision conflict. |
| `/projects/:id/production` | Xem assets, voice, subtitles, render progress và preview | Quyền media/provenance, manifest version, step/job state, retry/cancel, QA kỹ thuật. |
| `/projects/:id/review` | Sửa scene/metadata, xem QA, duyệt final | Preview đúng artifact, render hash, metadata revision, invalidation khi sửa, người duyệt/thời điểm. |
| `/projects/:id/publish` | Xem account, yêu cầu đăng và theo dõi kết quả | Approval còn hiệu lực, OAuth/quota preflight, trạng thái `pending/uploading/unknown/published/failed`, link/ID; unknown có hành động đối soát thay vì retry mù. |
| `/settings` | Xem capability/provider/budget | Chỉ trạng thái cấu hình; secret input gửi server, không echo lại giá trị. |

Mỗi route có loading skeleton, empty hướng dẫn bước tiếp, validation inline, retryable error cùng correlation ID và blocked state giải thích nguyên nhân. Poll job có backoff và dừng terminal; reload lấy state từ server, không tin timer browser. Navigation theo breadcrumb kênh → project → bước; hiển thị rõ phase P0/P1, không cho P1 chưa triển khai xuất hiện như tính năng hoạt động. Keyboard navigation, label, focus return sau modal, màu/trạng thái không là tín hiệu duy nhất.

## Các quyết định duyệt

Script approval hiển thị script revision và các claim chưa nguồn; nhấn duyệt ghi actor/time. Final approval hiển thị MP4, QA, quyền/chi phí, title/description/thumbnail metadata, hash/revision; phải xác nhận đúng bản. Sửa bất kỳ input liên quan làm badge `approval invalidated`, vô hiệu hóa nút publish và chỉ retry các bước bị ảnh hưởng nếu manifest dependency cho phép. Export MP4/metadata vẫn có ở màn review như fallback, nhưng UI không gắn nhãn luồng đã hoàn tất nếu chưa có publish status.

P1 routes `/research`, `/strategy`, `/calendar`, `/analytics`, `/recommendations` thêm theo slice, giữ evidence và khả năng duyệt version. Không xây generic social inbox hoặc timeline editor phức tạp trong MVP. API contract ở [06](06_API_CONTRACTS.md).
