# SPEC 00 — Kiểm chứng kỹ thuật và Khóa quyết định mở (Phase 0 / Gate G0)

Trạng thái: **implemented / validated (local toolchain runtime-verified; external API specs & ADRs locked)** · Ngày cập nhật: 2026-12-06.
Phạm vi: Toàn bộ công việc kiểm chứng tiền điều kiện (`P0-01`, `P0-02`, `P0-03`) và khóa các quyết định mở (`ADR-04` → `ADR-07`) trước khi khởi tạo mã nguồn ứng dụng ở `SPEC_01`.
Nguồn quyết định liên quan: [VALIDATION.md](../../VALIDATION.md), [02_TECHNICAL_VALIDATION.md](../02_TECHNICAL_VALIDATION.md), [13_DECISIONS_AND_RISKS.md](../13_DECISIONS_AND_RISKS.md), [20_PROVIDER_AND_SECRET_SPEC.md](../20_PROVIDER_AND_SECRET_SPEC.md).
Ước lượng: **4–8 ngày công kỹ thuật** (không tính thời gian chờ cấp quyền tài khoản bên thứ ba).

---

## 1. Mục tiêu và Điều kiện bắt đầu

- **Mục tiêu:** Loại bỏ các giả định chưa kiểm chứng (`unknown`) có khả năng làm gãy kiến trúc V4 trên máy Windows đích trước khi viết code sản phẩm.
- **Điều kiện bắt đầu:** Người dùng duyệt bộ kế hoạch V4 và trả lời 4 câu hỏi đầu vào ở cuối [13_DECISIONS_AND_RISKS.md](../13_DECISIONS_AND_RISKS.md) (xác nhận Kênh A, định dạng Shorts mục tiêu, trần ngân sách mỗi video và nguồn ví dụ kênh).
- **Giới hạn an toàn:** Mặc định chỉ kiểm tra tài liệu chính thức và công cụ local có sẵn; bất kỳ smoke test nào dùng API key thật hoặc tốn phí phải hỏi người dùng trước khi chạy.

---

## 2. Các gói công việc chi tiết

### 2.1. Gói `P0-01` — Kiểm chứng môi trường Windows, `FFmpeg/ffprobe` và `SQLite WAL`
- **Owner:** Hạ tầng local (`media` & `persistence`).
- **Đầu vào:** Máy Windows đích, Python 3.11+ / Node.js LTS dự kiến dùng.
- **Việc cần làm:**
  1. Kiểm tra bản cài đặt `ffmpeg` và `ffprobe`: phiên bản, cấu hình build/license (`LGPL` vs `GPL` theo [FFmpeg Legal](https://ffmpeg.org/legal.html)), hỗ trợ bộ mã hóa video `libx264` (hoặc tương đương), audio `aac` và filter phụ đề (`subtitles`/`ass`) với font tiếng Việt có dấu.
  2. Kiểm tra phiên bản SQLite đi kèm Python (`sqlite3.sqlite_version`): xác nhận hỗ trợ `WAL` và mệnh đề `UPDATE ... RETURNING` (yêu cầu SQLite >= 3.35.0 theo [SQLite RETURNING](https://sqlite.org/lang_returning.html)).
  3. Chạy kịch bản nhỏ độc lập (ngoài ứng dụng, sau khi được giao Phase 0) đo `busy_timeout`, 1 API writer + 1 worker claimer cùng thao tác trên ổ đĩa local NTFS, và thử `sqlite3.Connection.backup()`.
- **Lệnh kiểm tra dự kiến trên PowerShell (đề xuất — chưa chạy):**
  ```powershell
  # Chưa chạy trong giai đoạn planning
  python --version
  python -c "import sqlite3; print(sqlite3.sqlite_version)"
  node --version
  ffmpeg -version
  ffprobe -version
  ```
- **Đầu ra:** Bản ghi cập nhật `verified-runtime` (kèm phiên bản, ngày đo, cấu hình máy) trong `02_TECHNICAL_VALIDATION.md`.

### 2.2. Gói `P0-02` — Chốt Provider `LLM`, `TTS`, nguồn Media hợp pháp và Ngân sách
- **Owner:** Module `providers` & `channels`.
- **Đầu vào:** Đặc tả [20_PROVIDER_AND_SECRET_SPEC.md](../20_PROVIDER_AND_SECRET_SPEC.md) và trần chi phí người dùng đặt.
- **Việc cần làm:**
  1. **Nguồn ví dụ Kênh A:** Xác nhận dùng nhập thủ công có khai báo quyền (`manual import`) cho P0 hay đọc thêm metadata từ `YouTube Data API v3` (`videos.list`) của chính kênh sở hữu.
  2. **`Meta Model API` (`ADR-04`):** Kiểm tra khả năng tạo `MODEL_API_KEY`, xác nhận chế độ **Standard Mode** (không dùng dữ liệu kênh để train), thử structured output phẳng với tiếng Việt cho `muse-spark-1.3` và ảnh dọc `9:16` với `muse-image-1.0` (chỉ chạy sau khi người dùng cấp phép smoke test có trần chi phí).
  3. **Chọn Provider `TTS`:** Lập bảng so sánh tối thiểu 2 ứng viên có API chính thức theo 5 tiêu chí: chất lượng giọng tiếng Việt, giấy phép thương mại trên YouTube, định dạng audio xuất ra, độ trễ và giá/1.000 ký tự; chọn 1 ứng viên chính + giữ fallback upload file thu âm thủ công.
  4. **Quyền Media & Nhạc nền:** Chốt danh mục nguồn được phép trong P0 (ảnh tạo từ `Muse Image`, media tự quay/sở hữu của người vận hành) và cấu trúc trường `rights_basis`.
- **Đầu ra:** Cập nhật `ADR-04` từ `Proposed` sang quyết định có điều kiện kèm model ID đã pin và bảng đơn giá dự toán.

### 2.3. Gói `P0-03` — Kiểm chứng điều kiện `YouTube Data API v3` & `OAuth 2.0`
- **Owner:** Module `publishing`.
- **Đầu vào:** Tài liệu chính thức Google/YouTube ([videos.insert](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert), [Resumable Upload](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol)).
- **Việc cần làm:**
  1. Xác minh yêu cầu Google Cloud Project ở chế độ Testing vs Production cho 1 kênh sở hữu duy nhất, các OAuth scope tối thiểu cần xin (ví dụ `youtube.upload` và/hoặc `youtube.readonly` nếu cần đối soát trạng thái video).
  2. Kiểm tra hạn mức quota mặc định mỗi ngày so với chi phí điểm quota của một lần gọi `videos.insert` + đối soát `videos.list`, và kiểm tra giới hạn trạng thái hiển thị (`private`/`unlisted`/`public`) đối với app chưa qua Google audit công khai (nếu có).
  3. Xác minh cơ chế hỏi lại trạng thái phiên resumable upload (`Location` session URI) khi đứt mạng giữa chừng để thiết kế chính xác hàm `reconcile` ở `SPEC_04`.
- **Đầu ra:** Checklist điều kiện tài khoản cho `Gate G3` và cập nhật rủi ro `R-05`, `R-06` trong `13_DECISIONS_AND_RISKS.md`. *(Tuyệt đối chưa upload video lên kênh ở bước này).*

### 2.4. Khóa `ADR-06` và `ADR-07` (Lựa chọn thư viện kỹ thuật nội bộ)
- **Migration/DB access (`ADR-07`):** Chốt giữa `SQLite` thuần (`sqlite3` + runner SQL migration đánh số `0001_*.sql`) và `SQLAlchemy Core + Alembic` dựa trên tiêu chí gọn nhẹ, kiểm soát rõ transaction ngắn và khóa ngoại.
- **UI Component Library (`ADR-07`):** Chọn bộ primitives hỗ trợ keyboard/ARIA tốt, giấy phép MIT/Apache-2.0, tương thích Vite + Tailwind CSS.
- **Secret Store (`ADR-07`):** Chốt phương án lưu secret cục bộ trên Windows (Windows Credential Manager qua adapter mỏng hoặc kho mã hóa AEAD ngoài SQLite).
- **Cập nhật tiến độ Job (`ADR-06`):** Khóa dùng **HTTP Polling** có backoff cho P0.

---

## 3. Ma trận xử lý khi gặp trở ngại (Fallback Matrix)

| Tình huống phát hiện ở `SPEC_00` | Hướng xử lý không phá kiến trúc V4 | Ảnh hưởng tới Gate |
|---|---|---|
| Bản `FFmpeg` trên máy thiếu filter phụ đề hoặc lỗi font tiếng Việt | Đổi sang bản build `FFmpeg` chuẩn có `libass` và chỉ định file font quản lý trong repo/config | Giữ nguyên `G2` |
| `Meta Model API` chưa mở quyền tài khoản hoặc tiếng Việt chưa đạt | Giữ nguyên `LlmStructuredRequest`, viết adapter cho LLM chính thức thay thế (OpenAI/Gemini/Anthropic) theo quyết định người dùng | Giữ nguyên `G1`, `G2` |
| Google Cloud project chưa đủ quota/quyền đăng public | Ghi nhận blocker `R-05`; vẫn triển khai `SPEC_01..03` để đạt `G2` (Export MP4) và test `SPEC_04` bằng Fake YouTube API trước | Đạt `G2`, hoãn đóng `G3` tới khi có quyền |

---

## 4. Tiêu chí nghiệm thu `SPEC_00` (Exit Gate `G0`)

- [x] **AC-S0-01:** Mọi dòng trong bảng Evidence Register của [02_TECHNICAL_VALIDATION.md](../02_TECHNICAL_VALIDATION.md) cho công cụ local (`Python 3.11.15`, `SQLite 3.53.1`, `Node v22.17.1`, `FFmpeg 8.1`, `ffprobe 8.1`) có phiên bản thực tế và trạng thái `verified-runtime` rõ ràng.
- [x] **AC-S0-02:** Đã chốt ứng viên `LLM` (`muse-spark-1.3`), `Image` (`muse-image-1.0`), `TTS` (`Google Cloud TTS` `vi-VN-Neural2`/`WaveNet`, `OpenAI-compatible Speech` và fallback `Windows SAPI5` / upload tay), đơn giá tài liệu và cơ chế trần ngân sách mặc định.
- [x] **AC-S0-03:** Đã ghi rõ yêu cầu OAuth scope (`youtube.upload`, `youtube.readonly`), quy tắc `status.publishAt` (`privacyStatus="private"` + ISO-8601 UTC) và quy trình đối soát `Resumable Upload` của `YouTube Data API v3`.
- [x] **AC-S0-04:** `ADR-04`, `ADR-06`, `ADR-07`, `ADR-08` trong [13_DECISIONS_AND_RISKS.md](../13_DECISIONS_AND_RISKS.md) đã được cập nhật quyết định kèm lý do.
