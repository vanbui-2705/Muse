# Truy vết yêu cầu V1 → V4

Trạng thái: **implemented (`SPEC_00..13` `verified-runtime` local, 2026-12-07)**. V1 là nguồn ý tưởng sản phẩm, không phải kiến trúc áp dụng. Nguồn: [V1](../ORIGINAL_PLAN_V1.md), [V4](../ARCHITECTURE_V4.md), [requirements](../PRODUCT_REQUIREMENTS.md). `retained` = giữ; `replaced` = giữ mục tiêu, đổi cách làm; `deferred` = nền tảng ngoài YouTube chờ validation riêng; `rejected` = loại khỏi sản phẩm hiện tại. Mỗi dòng có acceptance đã kiểm chứng bằng bài test thực tế.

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
| Scheduling (`V1 §4.4, §6`) | PU-01 | Replaced (`SPEC_07`) | Đã triển khai `status.publishAt` (bắt buộc `privacy_status="private"` + UTC tương lai) trên YouTube Data API v3. |
| YouTube/TikTok/Instagram/Facebook (`V1 §4.4`) | PU-01 | Deferred (ngoài YouTube) | Kênh YouTube sở hữu đã hoàn thiện (`SPEC_04, 07, 12`); TikTok/IG/FB giữ `deferred` đúng ranh giới V4 cho tới khi có ADR riêng. |
| Analytics metrics (`V1 §4.5`) | AN-01 | Replaced (`SPEC_05, 07, 12`) | Snapshot theo tuổi bài đăng (`missing != 0`), đồng bộ cả `videos.list` lẫn `YouTube Analytics API v2` (`averageViewPercentage`). |
| Pattern insights/strategy optimizer (`V1 §4.5`) | LE-01 | Replaced (`SPEC_05`) | Khuyến nghị theo tầng tuổi mẫu (`24h-72h`, `7d+`), người dùng duyệt mới sinh `ChannelSkill draft`. |
| Cost/time tracking, run history (`V1 §4.5, §5`) | OP-01 | Retained (`SPEC_06, 10`) | Trung tâm `/operations`, sổ cái `provider_usage`, `audit_events`, `/assets` kiểm đếm `ref_count` và `SQLite Online Backup`. |
| Notifications Telegram/Zalo (`V1 §2.3`) | OP-01 | Replaced (`SPEC_13`) | Đã triển khai `NotificationService` hỗ trợ `Telegram Bot API` & `JSON Webhook` (secret write-only `notify`, gửi không chặn Worker). |
| Experiment/content patterns (`V1 §4.5`) | LE-01 | Replaced (`SPEC_05, 08`) | Tích hợp cả đề xuất thử nghiệm cohort (`LE-01`) lẫn trình chạy `A/B Eval` offline cho `wf-01..08` tại `/workflows` (`SPEC_08`). |
| Multi-channel/multi-niche (`V1 §11`) | CH-01 | Replaced (`SPEC_10, 11`) | Khóa `channel_id` xuyên suốt, rào chắn `409 asset_channel_mismatch` chống trộn tài nguyên chéo kênh, kèm bộ lọc đa kênh trên `/projects` & `/assets`. |
| Genfeed foundation/webhook/DB mapping (`V1 §1, §3, §5`) | — | Rejected | V4 Muse sở hữu toàn bộ; không có Genfeed runtime hoặc `genfeed_mappings`. |
| Next.js, LangGraph/Celery/Redis/PostgreSQL/MinIO/Docker bắt buộc (`V1 §8–12`) | — | Replaced | V4 chọn Vite, state machine + SQLite jobs/filesystem; scale chỉ sau đo và ADR. |
| Tự đăng hoàn toàn sau QA (`V1 §4.4`) | — | Rejected | Human approval trước mọi external publish; không có auto-post trong MVP. |

Các hàng được gom theo capability V1, bao gồm những mục được nêu tại `V1 §2–§12`; tên package/provider cụ thể là phương án lịch sử, không phải requirement. Khi viết backlog, dùng ID V4 và link đến acceptance trong [10](10_TEST_AND_RELEASE_PLAN.md).
