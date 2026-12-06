# Luồng ưu tiên: kênh A → Channel Skill → video → duyệt → đăng

Ngày ghi nhận: 2026-11-30. Đây là đặc tả sản phẩm theo hướng người dùng vừa chốt, bổ sung cho [Architecture V4](../ARCHITECTURE_V4.md) và [Product requirements](../PRODUCT_REQUIREMENTS.md). Chưa có chức năng nào trong luồng được tuyên bố đã triển khai hoặc xác minh runtime.

## Hai vòng khác nhau

**Vòng đầu tiên (P0):** thiết lập một kênh sở hữu → phân tích nội dung mẫu của chính kênh → tạo và duyệt `ChannelSkill` → nhập chủ đề → tạo/sửa video → QA và duyệt → đăng qua API chính thức của YouTube. Đây là đường tới first end-to-end release. Xuất MP4 là mốc kỹ thuật và fallback.

**Vòng nâng cấp (P1):** nghiên cứu thị trường/đối thủ → chấm điểm cơ hội → chiến lược và lịch → analytics → đề xuất cải thiện. Nó có thể gợi ý sửa skill/chiến lược cho video tương lai, nhưng không chặn video đầu tiên và không tự sửa phiên bản đang dùng.

```mermaid
flowchart LR
  A[Owned channel A] --> B[Import authorized examples]
  B --> C[Analyze Channel DNA]
  C --> D[Propose Channel Skill v1]
  D --> E[Operator edits and approves]
  E --> F[Topic for channel A]
  F --> G[Script and storyboard]
  G --> H[Script approval]
  H --> I[Assets, voice, captions, FFmpeg render]
  I --> J[QA, preview, revise]
  J --> K[Final approval of render and metadata]
  K --> L[Official YouTube upload]
  L --> M[Platform status and link]
  N[Market research and analytics - P1] -. recommendations .-> D
```

## `ChannelSkill` là gì

`ChannelSkill` là **cấu hình nghiệp vụ có phiên bản** cho việc tạo video của một kênh trong Muse Core, không phải mã Python, shell command hay skill của Muse Code CLI. Nó lưu các quy tắc mà người vận hành có thể đọc/sửa: đối tượng khán giả, niche, ngôn ngữ, giọng điệu, nhóm chủ đề, kiểu hook, cấu trúc script, độ dài/cảnh, phong cách hình và giọng đọc, CTA, điều cấm, yêu cầu nguồn/kiểm tra claim và output template. Mỗi kết luận rút ra từ ví dụ kênh có nguồn và mức tin cậy; LLM inference được ghi là đề xuất, không coi là sự thật về khán giả.

`ChannelSkill` có `channel_id`, `version`, trạng thái `draft/approved/retired`, `source_snapshot_ids`, `approved_at` và người duyệt. Một video giữ `skill_version_id` bất biến. Chỉnh skill tạo phiên bản mới cho video sau; không âm thầm thay input hoặc approval của video cũ. Skill chỉ điều khiển prompt có cấu trúc và template đã kiểm tra, không được phép tạo lệnh FFmpeg tùy ý.

## Hành vi từng bước và gate

| Bước | Input → output | Quyết định/nghiệm thu tối thiểu |
|---|---|---|
| 1. Thiết lập kênh | Tên/ID kênh sở hữu, mục tiêu, ngôn ngữ; ví dụ video hoặc metadata được phép truy cập → `ChannelProfile` và observations | Có nguồn, ngày lấy, quyền sử dụng; nhập thủ công vẫn chạy khi API chưa được cấp quyền |
| 2. Phân tích kênh | Observations → đề xuất Channel DNA và `ChannelSkill` | Hiển thị ví dụ nào dẫn đến quy tắc nào; đánh dấu phần suy đoán; người dùng sửa/duyệt v1 |
| 3. Tạo nội dung | Skill v1 + topic → script, claims, storyboard, metadata nháp | Người dùng thấy nguồn/claim, sửa và duyệt script revision trước khi mua/tạo asset |
| 4. Sản xuất | Script revision + skill v1 + licensed/user assets + TTS → versioned `VideoManifest` và MP4 | FFmpeg/ffprobe chạy trong worker; một render/lần; progress, cancel/retry, checksum, provenance và chi phí được lưu |
| 5. Duyệt/sửa | MP4 preview + QA report → edits hoặc final approval | Sửa cảnh/script/metadata tạo revision mới, chỉ dựng lại phần ảnh hưởng nếu khả thi; final approval gắn render hash và metadata revision |
| 6. Đăng | Final approval + owned account → publish attempt/status/platform ID | Chỉ gọi official API sau khi người dùng phê duyệt đúng bản; timeout không rõ kết quả chuyển sang đối soát, không tự upload lần nữa |

Meta Model API là ứng viên cho phần phân tích, script/storyboard và ảnh; cần xác minh quyền truy cập/giá trước khi gọi thật. Muse Image tạo ảnh tĩnh; `Muse Video` chưa được coi là dependency tạo MP4. Muse Code CLI giúp phát triển repo, không phải runtime của web. FFmpeg/ffprobe ghép và kiểm tra video cuối; TTS cần một provider được xác minh riêng. Xem [Meta Model API](https://dev.meta.ai/docs/quickstart), [model list](https://dev.meta.ai/docs/models), [Muse Video announcement](https://ai.meta.com/blog/introducing-muse-image-muse-video-msl/).

## Ranh giới phát hành và phần để sau

- **Technical gate:** kênh A và skill v1 đã duyệt → chủ đề → MP4 có tiếng, phụ đề đúng thời gian, QA và export; test với fixture và provider thật báo riêng.
- **First end-to-end release:** technical gate cộng official YouTube upload trên kênh sở hữu đã cấp quyền, xác nhận platform ID/status. Cần xác minh OAuth/quota trước và ủy quyền riêng cho lần đăng live.
- **P1:** market/competitor research, opportunity score, strategy/calendar, analytics snapshots, learning recommendations và cân nhắc skill v2. Không hứa các tính năng này đã có trong first release.
- **Không dùng:** Genfeed, Postiz hay MoneyPrinterTurbo làm foundation/runtime; không lấy chức năng nghiên cứu từ việc tìm stock media; không tự đăng nội dung công khai khi chưa có final approval.

## Quyết định còn mở

1. Nguồn ví dụ ban đầu: chỉ nhập thủ công, hay đọc các video thuộc kênh sở hữu sau OAuth? Tài liệu phase 0 phải kiểm tra field/quota thực tế.
2. Tiêu chí tối thiểu để suy ra skill từ ít ví dụ: cần giới hạn số lượng, độ mới và cách hiển thị confidence; chưa đặt con số tùy ý.
3. Kênh A mặc định là YouTube Shorts theo product baseline; cần xác nhận nếu tài khoản đích khác.
4. Provider TTS và media/ảnh nào có quyền, chất lượng và chi phí phù hợp; không gọi API trả phí trong planning.
