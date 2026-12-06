# Xác minh kỹ thuật và evidence register

Trạng thái: **proposed, read-only research** · 2026-11-30. `verified-docs` chỉ nói tài liệu chính thức có mô tả; `verified-source` cần đọc mã phiên bản; `verified-runtime` cần chạy trên môi trường đích. Không có claim nào dưới đây đã đạt `verified-runtime`. Giá, hạn mức và capability có thể đổi; kiểm tra lại ngay trước tích hợp.

| Claim/đề xuất | Evidence | Mức | Chưa biết / phép thử sau khi được phép |
|---|---|---|---|
| SQLite WAL cho đọc đồng thời, nhưng một writer tại một thời điểm | [SQLite WAL](https://sqlite.org/wal.html) | verified-docs | Đo contention, `busy_timeout`, claim/lease/restart trên một host Windows; không đặt DB trên network filesystem. |
| Claim job có thể dùng transaction SQL + `RETURNING` | [SQLite RETURNING](https://sqlite.org/lang_returning.html) | verified-docs | Chọn phiên bản SQLite bundled của Python; test hai claimer tranh một job và crash trước/sau commit. |
| SQLite có Online Backup API | [SQLite backup](https://sqlite.org/backup.html) | verified-docs | Thiết kế snapshot DB cùng media và test restore; copy file DB trần khi đang ghi chưa phải phương án. |
| FFmpeg/ffprobe xử lý và đọc metadata media; license phụ thuộc build | [FFmpeg](https://ffmpeg.org/ffmpeg.html), [ffprobe](https://ffmpeg.org/ffprobe.html), [legal](https://ffmpeg.org/legal.html) | verified-docs | Chưa kiểm tra executable/build/codec Windows; render fixture 9:16, audio, subtitle, timeout, license của binary chọn. |
| Meta Model API là ứng viên LLM/Image, không phải Muse Code CLI runtime | [Meta overview](https://dev.meta.ai/docs/overview), [quickstart](https://dev.meta.ai/docs/quickstart) | verified-docs | Account/key/terms/cost, schema output, rate limit và chất lượng tiếng Việt chưa xác minh; model ID chọn và pin sau smoke test. |
| TTS cho narration | Chưa chọn provider | unknown | So quyền thương mại, chất lượng tiếng Việt, audio format, latency, giá, quota; manual audio fallback không chứng minh TTS tự động. |
| Media có thể dùng hợp pháp | Chưa chọn nguồn/asset | unknown | Ghi license/usage/attribution per asset; user upload cũng cần xác nhận quyền. |
| YouTube API có upload và OAuth cho thao tác ghi | [videos.insert](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert), [OAuth](https://developers.google.com/youtube/data/guides/authentication), [resumable](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol) | verified-docs | Chưa biết quota/account/consent thực tế; thử upload kênh sở hữu sau ủy quyền riêng; kiểm tra khả năng đối soát timeout. |
| Owned-channel example data qua API | [videos.list](https://developers.google.com/youtube/data/reference/rest/v3/videos/list) chỉ mô tả metadata | verified-docs | Kiểm tra field/quyền của kênh A; P0 manual import có nguồn, không giả định có transcript hoặc audience insights. |
| Migration/ORM, UI library, SSE/polling | V4 để mở | unknown | Spike so khối lượng schema, khả năng migration/rollback; test reconnect và accessibility trước chọn. |

## Gate quyết định và fallback

1. **Gate 0A, media+DB:** kiểm tra phiên bản/codec FFmpeg và SQLite trên Windows; nếu lỗi, chọn binary/build hoặc sửa implementation cục bộ, không tự chuyển hạ tầng.
2. **Gate 0B, provider:** so Meta LLM + TTS + media theo quyền, output schema, chi phí có trần; nếu Meta không phù hợp, thay adapter LLM và giữ domain contract. Image có thể dùng asset người dùng có quyền. Không tuyên bố arbitrary-topic AI path hoạt động từ fixture.
3. **Gate 0C, publish:** kiểm tra YouTube OAuth, quota, account và upload requirements; nếu bị chặn, export MP4 vẫn là technical fallback, nhưng end-to-end release chưa đạt.
4. **Gate 0D, vận hành:** test SQLite queue, lease/restart, media backup/restore và resource trên máy đích. Chỉ đề xuất PostgreSQL/broker khi số đo và ADR cho thấy cần.

Không cài/chạy thử trong planning. `docs/plan/15`–`16` về MoneyPrinterTurbo là lịch sử, không làm gate hoặc dependency. Quyết định còn mở và rủi ro ở [13](13_DECISIONS_AND_RISKS.md).
