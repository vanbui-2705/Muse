# SPEC 09 — Kết xuất Chuyên nghiệp (`Ken Burns` Thật, Phụ đề Karaoke Highlight từng cụm, Trích xuất Thumbnail `9:16`) và Đa Provider `LLM` Chính thức (Gate G9)

Trạng thái: **implemented (`verified-runtime` local, 2026-12-07)** · Ngày cập nhật: 2026-12-07.
Phạm vi: Nâng cấp chất lượng hình ảnh/phụ đề của video Shorts đầu ra và mở rộng khả năng thay thế linh hoạt Provider `LLM` theo đúng Fallback Matrix tại [SPEC_00](SPEC_00_VALIDATION_AND_SPIKES.md) & [13_DECISIONS_AND_RISKS.md](../13_DECISIONS_AND_RISKS.md) (`R-01`):
1. **Chuyển động `Ken Burns` mượt thực sự (`slow_zoom_in` / `slow_zoom_out`)** trong `SafeFfmpegRenderer`.
2. **Phụ đề `.ass` hỗ trợ chế độ `Karaoke Highlight` (`\kf` tô sáng theo tiến độ đọc)** trong vùng an toàn `9:16` của YouTube Shorts.
3. **Tự động trích xuất Ảnh bìa `Thumbnail 9:16` (`1080x1920` PNG)** gắn kèm mỗi `render_artifacts` để xem trước và đóng gói trong gói Export `.zip`.
4. **Đa Adapter `LLM` Chính thức (`MUSE_LLM_BACKEND=fake | meta | openai | gemini`):** Bổ sung `OpenAiCompatibleLlmAdapter` dùng được cho cả `OpenAI API` (`/v1/chat/completions`) và `Google Gemini OpenAI-compatible API`, giữ nguyên JSON Schema phẳng, rào `<untrusted_input>` và kiểm soát ngân sách.

---

## 1. Quy tắc Kỹ thuật & An toàn

1. **Chuyển động `Ken Burns` kiểm soát cứng bằng template (`SafeFfmpegRenderer`):**
   - Với `motion_preset == "slow_zoom_in"` / `"slow_zoom_out"` trên template `shorts_kenburns_clean_v1`: phóng ảnh lên khung trung gian rồi dùng biểu thức `zoompan` / `crop` tính toán sẵn từ hằng số Python (`fps=30`, `s=1080x1920`), **không nhúng bất kỳ chuỗi văn bản nào từ người dùng hay LLM vào biểu thức filter**.
2. **Phụ đề Karaoke Highlight (`subtitle_style: "clean" | "karaoke_highlight"`):**
   - Trong `write_shorts_ass_subtitles`, chia thời lượng từng câu phụ đề theo độ dài từ và gắn thẻ chuẩn SubStation Alpha `{\kf<centiseconds>}` để màu chữ chuyển mượt từ `SecondaryColour` sang `PrimaryColour` đúng nhịp giọng đọc; mọi ký tự `{`, `}`, `\` từ nội dung gốc vẫn bị lọc sạch trước khi bọc thẻ `\kf`.
3. **Trích xuất Ảnh bìa `Thumbnail 9:16`:**
   - Ngay sau khi `FFmpeg` kết xuất `final_output.mp4`, trích xuất 1 khung hình đại diện rõ nét (`-ss 0.5 -frames:v 1`) ra PNG `1080x1920`, lưu nguyên tử vào `storage/renders/{project_id}/{artifact_id}_thumb.png`, ghi nhận `thumbnail_asset_id` trên `render_artifacts` và đính kèm `thumbnail.png` vào gói `.zip` của `POST /projects/{id}/export`.
4. **Đa Adapter `LLM` (`OpenAiCompatibleLlmAdapter`):**
   - Đọc secret từ `SecretStoreService` (`meta` hoặc `openai`/`gemini` qua cấu hình `MUSE_LLM_BACKEND`), chuẩn hóa toàn bộ mã lỗi `401/403 -> auth`, `429 -> rate_limited`, `>=500 -> unavailable`, parse lại qua `Pydantic` nghiêm ngặt và ghi nhận token vào `provider_usage`.

---

## 2. Tiêu chí nghiệm thu (`Gate G9`)

- [x] **AC-S9-01 (Real FFmpeg Ken Burns + Karaoke ASS + Thumbnail):** Chạy render thực tế với `shorts_kenburns_clean_v1` + karaoke highlight sinh ra cả MP4 `1080x1920` đạt `ffprobe` QA lẫn ảnh `thumbnail.png` `1080x1920`, và gói Export `.zip` chứa đủ `{video.mp4, thumbnail.png, metadata.json, provenance.json}`.
- [x] **AC-S9-02 (Multi-Provider LLM Fallback):** Kiểm thử HTTP mock xác nhận `OpenAiCompatibleLlmAdapter` thực thi trọn vẹn cả 3 tác vụ (`extract_dna`, `synthesize_skill`, `generate_script_bundle`), bắt đúng lỗi schema/rate-limit và ghi nhận đúng token usage.
