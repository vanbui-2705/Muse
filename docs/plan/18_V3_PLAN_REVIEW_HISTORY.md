# Lịch sử rà soát kế hoạch dưới baseline V3

> Lưu để truy vết quyết định cũ. [Architecture V4](../ARCHITECTURE_V4.md) và [14_PLAN_REVIEW.md](14_PLAN_REVIEW.md) là tài liệu hiện hành; các khuyến nghị MoneyPrinterTurbo/V3 bên dưới đã được thay thế.

> Các tham chiếu `file:line` bên dưới ghi theo bản tài liệu tại thời điểm rà soát V3; số dòng có thể đã đổi sau khi đồng bộ V4. Dùng tài liệu V4 và bản review hiện hành khi xác nhận quyết định mới.

> Cập nhật 2026-11-29: người dùng đã yêu cầu phát triển từ source MoneyPrinterTurbo. Repo upstream đã được clone và metadata package đã được kiểm tra ở mức source; xem [15_MPT_BASELINE_AND_REFACTOR.md](15_MPT_BASELINE_AND_REFACTOR.md). Nhận xét R06 dưới đây phản ánh thời điểm rà soát 2026-11-28, trước khi clone, và chưa phải kết luận runtime.

> Kiểm kê tái sử dụng source ngày 2026-11-29: xem [16_MPT_REUSE_AUDIT.md](16_MPT_REUSE_AUDIT.md). Theo 11 nhóm yêu cầu V3, 3 nhóm có mã dùng được một phần, 8 nhóm cần nghiệp vụ Muse mới; 0 nhóm đáp ứng đầy đủ. Đây là phép đếm nhóm yêu cầu, không phải phần trăm công sức hoặc tiến độ sản phẩm. Runtime chưa xác minh.

Ngày rà soát: 2026-11-28. Phạm vi: tài liệu trong repo; chưa kiểm chứng source bên ngoài, API, dependency hoặc runtime. Đây là danh sách vấn đề cần giải quyết trong kế hoạch chi tiết, không phải kết luận rằng hệ thống đã triển khai sai.

## Kết luận nhanh

Hướng V3 phù hợp mục tiêu local-first, nhưng repo hiện mới có tài liệu định hướng. Chưa có 15 đầu ra `docs/plan/` mà `CODEX_TASK.md:25-39` yêu cầu; vì vậy chưa đủ đặc tả để bắt đầu code hay nghiệm thu MVP. Các điểm P0 dưới đây có thể làm sai thứ tự triển khai hoặc tạo ra bản demo không đạt tiêu chí sản phẩm.

## Vấn đề theo mức ưu tiên

| ID | Mức | Nhận xét và bằng chứng | Quyết định/việc cần bổ sung |
|---|---|---|---|
| R01 | P0 | Hành trình đầu tiên bắt đầu bằng Channel DNA (`docs/PRODUCT_REQUIREMENTS.md:22`), nhưng roadmap mới xây Channel DNA ở Phase 3, sau vertical slice Phase 2 (`docs/IMPLEMENTATION_ROADMAP.md:9-10`). | Đưa Channel DNA tối thiểu (profile thủ công một kênh) vào trước hoặc cùng vertical slice; phần versioning/strategy nâng cao có thể làm sau. |
| R02 | P0 | Hành trình đầu tiên yêu cầu “generate/edit script”, giọng nói nghe được và MP4 có phụ đề (`docs/PRODUCT_REQUIREMENTS.md:22,31`), trong khi gate Phase 2 chỉ yêu cầu fixture providers (`docs/IMPLEMENTATION_ROADMAP.md:9,17`) và không cần paid API. Fixture không chứng minh hệ thống tạo nội dung từ chủ đề tự do. | Tách hai gate: pipeline offline với script/media/voice đầu vào hợp lệ và user flow tạo script từ chủ đề qua provider đã xác thực. Ghi rõ provider miễn phí/local nào thực sự đáp ứng, hoặc coi phần sinh tự động là chưa đạt. |
| R03 | P0 | Có phê duyệt script và phê duyệt cuối sau QA (`docs/ARCHITECTURE_V3.md:47-48`), nhưng acceptance chỉ nói approval gắn content revision và render hash (`docs/PRODUCT_REQUIREMENTS.md:33`). Script approval diễn ra trước khi có render hash. | Định nghĩa hai loại approval với đối tượng, revision/hash, người duyệt, thời điểm, transition guard và quy tắc vô hiệu hóa riêng. Publish chỉ dùng final approval của đúng render và metadata. |
| R04 | P0 | Phase 2 đòi retry/cancel (`docs/IMPLEMENTATION_ROADMAP.md:9`), nhưng Phase 4 mới đưa per-scene recovery, budget, QC và revision approval (`docs/IMPLEMENTATION_ROADMAP.md:11`); trong khi user journey đầu tiên vẫn cần review/export (`docs/PRODUCT_REQUIREMENTS.md:22`). | Ghi rõ phạm vi retry/cancel ở Phase 2; đưa QA tối thiểu, quyền media, chi phí và approval cho export vào slice đầu; để per-scene recovery nâng cao ở Phase 4. |
| R05 | P0 | V3 yêu cầu publish idempotent và xử lý kết quả không chắc chắn (`docs/ARCHITECTURE_V3.md:51`), nhưng chưa định nghĩa chính sách khi upload đã thành công ở nền tảng mà DB chưa ghi. Tự retry có thể đăng trùng. | Thiết kế `unknown_remote_outcome`, khóa operation theo content/render/account, bước đối soát remote và ngưỡng chuyển sang người kiểm tra; không retry upload khi chưa xác định trạng thái. Kiểm chứng khả năng tra cứu của API trước khi cam kết tự động đối soát. |
| R06 | P0 | MoneyPrinterTurbo/`mpt` chưa xác minh identity, interface, license, khả năng Windows (`docs/VALIDATION.md:3,6-9`). V3 vẫn nêu adapter này trong stack/production (`docs/ARCHITECTURE_V3.md:26,33`). | Đặt FFmpeg làm phương án chuẩn có thể lập kế hoạch ngay; chỉ chọn MoneyPrinterTurbo sau ADR có bằng chứng source/docs và smoke test ở giai đoạn được phép. Không đưa `mpt` vào dependency mặc định. |
| R07 | P1 | V3 nói file được ghi atomic rồi đăng ký DB (`docs/ARCHITECTURE_V3.md:43`), nhưng DB và filesystem không thể commit trong một transaction chung. Backup cũng yêu cầu DB và asset khôi phục cùng nhau (`docs/ARCHITECTURE_V3.md:57`). | Viết giao thức staging → hash/verify → DB commit → cleanup/reconcile orphan, cùng manifest backup và quy trình restore thử. Định nghĩa retention/disk quota. |
| R08 | P1 | State machine liệt kê tuyến tính research/strategy đến publish (`docs/ARCHITECTURE_V3.md:47-51`) nhưng manual-topic flow bỏ qua các stage này (`docs/PRODUCT_REQUIREMENTS.md:22`). Chưa có trạng thái lỗi, sửa revision, quay lại bước trước, hoặc nhiều render. | Tách trạng thái business của content/render/publish và job; định nghĩa transition table có guards, invalidation và lựa chọn render hiện hành. Tránh một enum tuyến tính chứa mọi vòng đời. |
| R09 | P1 | `docs/PRODUCT_REQUIREMENTS.md:16` nói “export first; official YouTube integration after validation”, nhưng roadmap Phase 5 đặt upload/schedule/analytics sau Phase 4 (`docs/IMPLEMENTATION_ROADMAP.md:11-12`). Chưa có rõ ranh giới MVP kết thúc ở export hay bao gồm đăng tự động. | Chốt MVP release gate là export thủ công hay YouTube publish. Nếu YouTube là P1, loại account/OAuth khỏi đường tới MVP, nhưng giữ thiết kế approval trước publish. |
| R10 | P1 | V1 có hashtag theo chiến lược (`docs/ORIGINAL_PLAN_V1.md:543-547`), thông báo Telegram/Zalo tùy chọn (`docs/ORIGINAL_PLAN_V1.md:149-152`), agent runs và performance insights (`docs/ORIGINAL_PLAN_V1.md:675-678`). V3 không có bảng traceability phân loại từng chức năng. | Lập inventory V1→V3 với retained/replaced/deferred/rejected và rationale; không xem các thành phần hạ tầng V1 là yêu cầu sản phẩm. |
| R11 | P1 | Mục tiêu “reproducible” MP4 (`docs/PRODUCT_REQUIREMENTS.md:31`) chưa định nghĩa: cùng nội dung, cùng timeline hay byte-identical. Dữ liệu nguồn, provider và FFmpeg có thể đổi giữa các lần chạy. | Chốt tiêu chí nghiệm thu: manifest bất biến, source hash, tham số/tool version, thời lượng/dimensions/audio/subtitle trong tolerance; chỉ yêu cầu byte-identical nếu đã chứng minh trên môi trường cố định. |
| R12 | P1 | Chưa có data dictionary, API payload/error, idempotency key, ownership và schema version; V3 hiện gọi chúng là “candidates” (`docs/ARCHITECTURE_V3.md:39-43`), trong khi `CODEX_TASK.md:19-20` yêu cầu chi tiết. | Hoàn thành các tài liệu 05–07 trước khi giao task code về persistence/worker/publishing. |
| R13 | P2 | Giới hạn RAM 1–3 GB chỉ là giả thuyết (`docs/PRODUCT_REQUIREMENTS.md:36`), và phần cứng/ngân sách chưa có (`docs/VALIDATION.md:14-15`). | Không dùng con số này làm release gate; đo API, worker và render riêng trên máy đích rồi chọn giới hạn. |

## Ranh giới và trạng thái kiểm chứng

- Đã kiểm tra tài liệu nội bộ, không có mã ứng dụng hoặc `docs/plan/` trước lần rà soát này. Không chạy test, cài dependency, gọi API, hoặc xác minh hiệu năng.
- Các nhận xét về MoneyPrinterTurbo và YouTube chỉ phản ánh trạng thái **chưa xác minh trong repo**; chưa kết luận về khả năng thật của bên thứ ba.
- Quyết định kiến trúc V3 tiếp tục là baseline: một repo, modular monolith, SQLite WAL, một worker, local filesystem (`AGENTS.md:11-16`). Không khôi phục Genfeed/Postiz/LangGraph/Celery làm MVP.

## Thứ tự xử lý đề xuất

1. Chốt ranh giới MVP (export hay publish) và định nghĩa hai gate của first slice (R01–R04, R09).
2. Hoàn thành traceability V1, bằng chứng adapter/provider và ADR fallback (R06, R10).
3. Đặc tả state/schema/API, nhất là approval và ambiguous publishing (R03, R05, R07, R08, R12).
4. Viết backlog/test/release gate tương ứng; benchmark chỉ sau khi có runtime được phép (R11, R13).

## Cần người dùng xác nhận trước khi code

- MVP kết thúc ở MP4 export thủ công hay bao gồm publish YouTube trên kênh sở hữu?
- Đầu vào offline tối thiểu cho slice đầu: cho phép người dùng nhập script và cung cấp giọng nói/media, hay bắt buộc tự sinh từ topic mà không dùng paid API?
- Máy Windows đích và giới hạn chi phí/provider cụ thể sẽ được cung cấp ở giai đoạn validation nào?

Chưa viết các tài liệu `00`–`13`; kế hoạch chi tiết theo `CODEX_TASK.md` vẫn đang mở. Chưa đủ căn cứ để phê duyệt triển khai.
