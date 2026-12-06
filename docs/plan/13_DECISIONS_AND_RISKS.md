# ADR register, risks và câu hỏi mở

Trạng thái: **proposed**. `Accepted baseline` nghĩa V4 đã được dùng làm hướng lập kế hoạch, không có nghĩa runtime đã xác minh. Thay đổi quyết định cần ADR mới, tác động schema/API/task và cách migrate.

| ADR | Quyết định/alternative | Trạng thái và lý do |
|---|---|---|
| ADR-01 | Một Muse repo/modular monolith; không Genfeed/Postiz/MPT runtime | Accepted baseline từ V4; ownership rõ, giảm vận hành. |
| ADR-02 | SQLite WAL + local media + one worker/render; không broker/DB phân tán | Accepted baseline; phải qua contention/restart/backup tests. |
| ADR-03 | Muse `VideoManifest` + FFmpeg/ffprobe; không LLM shell commands | Accepted baseline; kiểm soát timeline và input. |
| ADR-04 | Meta Model API là LLM/Image candidate; TTS chọn riêng | Proposed; account/terms/cost/quality chưa xác minh. |
| ADR-05 | Official YouTube publish sau exact human approval; export fallback | Accepted product baseline; OAuth/account/quota và live call còn gate. |
| ADR-06 | Polling job status cho P0; SSE chỉ nếu reconnect UX cần | Proposed để đơn giản hóa; cần UI validation. |
| ADR-07 | Migration/ORM, component library, credential storage | Open; chọn sau spike/schema và môi trường đích. |

| Risk | Ảnh hưởng | Giảm thiểu / owner quyết định |
|---|---|---|
| R-01 Meta API/TTS không khả dụng, phí cao hoặc tiếng Việt kém | Không đạt arbitrary-topic AI video và G3 chưa thể đóng | Adapter thay được, manual fallback có nhãn nhưng không thay G2 provider; user chốt budget/provider sau evidence. |
| R-02 Ví dụ kênh thiếu quyền/metadata hoặc quá ít | Skill suy đoán sai | Manual import có rights/source, inference flags, user duyệt; user xác nhận nguồn. |
| R-03 SQLite writer contention/crash | Job trùng hoặc mất state | Atomic claim/lease, short transactions, crash matrix, đo trên máy đích; ADR scale nếu cần. |
| R-04 FFmpeg build/codec/license hoặc máy không đủ tài nguyên | Không render/QA đạt | Phase 0 kiểm tra build, fixture và resource; thay build/template trước khi đổi stack. |
| R-05 YouTube OAuth/quota/account/audit hạn chế | G3 bị chặn | Official docs và authorized owned-channel validation; export vẫn G2, không nhận G3. |
| R-06 Timeout upload mơ hồ | Đăng trùng hoặc mất bài | Operation key, resumable session nếu phù hợp, unknown state và đối soát; dừng auto retry. |
| R-07 Secret/media rights/prompt injection | Rò rỉ, vi phạm quyền hoặc thao tác sai | Server-side secret, managed paths, provenance, human QA và security tests. |
| R-08 Scope creep từ P1/lịch/đa nền tảng | Chậm video đầu | G1→G3 critical path; P1 có gate riêng. |

## Cần người dùng xác nhận trước code

1. Kênh A là kênh YouTube sở hữu nào và ví dụ đầu vào sẽ được nhập thủ công hay cấp quyền đọc từ API? Không yêu cầu credential trong plan.
2. Ngân sách trần cho LLM/TTS/ảnh mỗi video và nguồn media được phép sử dụng? Chưa đặt con số mặc định tùy ý.
3. Mục tiêu format đầu tiên: YouTube Shorts 9:16, ngôn ngữ/giọng đọc và độ dài mục tiêu cụ thể? Đây là assumption sản phẩm cần khóa cho acceptance.
4. Khi đến G3, video/tài khoản nào được phép dùng để test publish thật? Lệnh đăng live cần ủy quyền riêng tại thời điểm thực hiện.

Không chờ các câu trả lời này để hoàn thành tài liệu độc lập; chỉ giữ các task phụ thuộc ở trạng thái blocked cho tới khi có input. Mọi estimate ở [11](11_IMPLEMENTATION_ROADMAP.md) có uncertainty đó.
