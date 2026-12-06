# Truy vết yêu cầu V1 → V4

Trạng thái: **proposed**. V1 là nguồn ý tưởng sản phẩm, không phải kiến trúc áp dụng. Nguồn: [V1](../ORIGINAL_PLAN_V1.md), [V4](../ARCHITECTURE_V4.md), [requirements](../PRODUCT_REQUIREMENTS.md). `retained` = giữ; `replaced` = giữ mục tiêu, đổi cách làm; `deferred` = P1/later; `rejected` = loại khỏi sản phẩm hiện tại. Mỗi dòng có acceptance kiểm chứng được; không suy từ V1 rằng API tương ứng đã hoạt động.

| V1 feature / nguồn | ID V4 | Xử lý | Lý do, nghiệm thu và giai đoạn |
|---|---|---|---|
| Channel/brand profile, audience, niche, voice, goals (`V1 §4.2, §5.1`) | CH-01 | Replaced | Muse sở hữu `ChannelProfile`; P0 lưu phiên bản và phân tích ví dụ có provenance. |
| Ví dụ và phân tích kênh (V1 audience/topic analyzer) | CH-01, CH-02 | Replaced | P0 dùng ví dụ kênh sở hữu được phép dùng; hiển thị quan sát và suy luận riêng; duyệt `ChannelSkill` trước video. |
| Content pillars, KPI, 30-day plan (`V1 §4.2`) | ST-01 | Deferred | P1 strategy/calendar có version và duyệt; P0 chỉ định hướng tối thiểu trong skill. |
| Trend/competitor/topic collector (`V1 §4.1`) | RE-01 | Deferred | P1 chỉ dữ liệu được phép, lưu URL/ngày/độ sẵn có; không scraping trái điều khoản. |
| Opportunity scoring (`V1 §4.1`) | RE-02 | Deferred | P1 score giải thích được, weight version, missing data và confidence; không dùng số mẫu V1 như benchmark. |
| Idea/title/hook/hashtag/caption (`V1 §4.1, §4.4`) | CT-01 | Retained | P0 lưu draft metadata và revision; hashtag là đề xuất có duyệt, không tự đăng. |
| Script/storyboard/scene plan (`V1 §4.3`) | CT-01 | Retained | P0 từ skill version + topic; script có claim/source, revision và approval trước asset tốn phí. |
| Voice/TTS, images/B-roll, subtitles (`V1 §4.3`) | PR-01 | Replaced | P0 adapter TTS/media đã xác minh; asset có license/provenance; manifest và timing được kiểm tra. |
| FFmpeg render và QA (`V1 §4.3`) | PR-01, QA-01 | Retained | P0 MP4 9:16 có audio, phụ đề đúng thời gian, ffprobe QA và human review. |
| Human approval (`V1 §4.4`) | QA-01 | Replaced | Hai gate: script revision và final render hash + metadata revision; sửa bản liên quan hủy approval. |
| Publishing, status/retry (`V1 §4.4`) | PU-01 | Replaced | Muse gọi YouTube API chính thức sau OAuth validation; lưu external ID, đối soát timeout mơ hồ. |
| Scheduling (`V1 §4.4, §6`) | PU-01 | Deferred | Later; chỉ sau khi xác minh semantics/quota và owner scheduler. |
| YouTube/TikTok/Instagram/Facebook (`V1 §4.4`) | PU-01 | Deferred | YouTube sở hữu là P0; nền tảng khác later sau validation từng API/account. |
| Analytics metrics (`V1 §4.5`) | AN-01 | Deferred | P1 snapshot theo thời điểm, trường thiếu không thành 0, nguồn được lưu. |
| Pattern insights/strategy optimizer (`V1 §4.5`) | LE-01 | Deferred | P1 khuyến nghị có evidence/confidence, người dùng duyệt version mới; không tự tối ưu/đăng. |
| Cost/time tracking, run history (`V1 §4.5, §5`) | OP-01 | Retained | P0 job history, usage/cost ledger, error/progress; P1 so sánh hiệu suất. |
| Notifications Telegram/Zalo (`V1 §2.3`) | OP-01 | Deferred | Later; UI trạng thái đủ cho một operator P0. |
| Experiment/content patterns (`V1 §4.5`) | LE-01 | Deferred | P1 đề xuất thử nghiệm và so sánh theo tuổi nội dung, cỡ mẫu, yếu tố nhiễu. |
| Multi-channel/multi-niche (`V1 §11`) | CH-01 | Deferred | Thiết kế khóa `channel_id` từ đầu; mở rộng UI/vận hành sau kênh đầu. |
| Genfeed foundation/webhook/DB mapping (`V1 §1, §3, §5`) | — | Rejected | V4 Muse sở hữu toàn bộ; không có Genfeed runtime hoặc `genfeed_mappings`. |
| Next.js, LangGraph/Celery/Redis/PostgreSQL/MinIO/Docker bắt buộc (`V1 §8–12`) | — | Replaced | V4 chọn Vite, state machine + SQLite jobs/filesystem; scale chỉ sau đo và ADR. |
| Tự đăng hoàn toàn sau QA (`V1 §4.4`) | — | Rejected | Human approval trước mọi external publish; không có auto-post trong MVP. |

Các hàng được gom theo capability V1, bao gồm những mục được nêu tại `V1 §2–§12`; tên package/provider cụ thể là phương án lịch sử, không phải requirement. Khi viết backlog, dùng ID V4 và link đến acceptance trong [10](10_TEST_AND_RELEASE_PLAN.md).
