# SPEC 14 — Bộ Công cụ Cắt ghép Video Không Tốn Token AI (`Zero-Token Smart Editor`, `Long-to-Shorts Clipper` & Kho `Pexels Stock B-Roll` — Gate G14)

Trạng thái: **implemented (`verified-runtime` local, 2026-12-08)** · Ngày cập nhật: 2026-12-08.
Phạm vi: Bổ sung luồng sản xuất kênh **Cắt ghép / Biến đổi Video Dài thành Shorts / Ghép B-Roll Đa Nguồn Hợp lệ** chạy bằng **100% thuật toán Python + `FFmpeg` định sẵn (`0 AI Token`)**, giúp xây kênh tốc độ cao mà gần như không tốn chi phí gọi LLM hay sinh ảnh AI, đồng thời tuân thủ chặt chính sách bản quyền & chống lỗi *"Reused Content"* của YouTube:
1. **Quét Highlight từ Phụ đề `.srt`/`.vtt` Không Tốn Token (`wf-10` — `POST /api/v1/smart-edit/highlight-scan`):**
   - Bộ parse `.srt` / `.vtt` thuần Python (`0` token) tự động tìm `3–5` phân đoạn đắt giá nhất (`20–55s`) dựa trên mật độ câu hỏi mở đầu, từ khóa kích thích tò mò tiếng Việt/Anh, con số dẫn chứng và nhịp nói tự nhiên, kèm chuyển đổi thẳng sang phụ đề `Karaoke Highlight .ass`.
2. **Dựng & Hậu kỳ Tự động bằng `FFmpeg` Không Tốn Token (`wf-09` — `POST /api/v1/projects/{id}/smart-edit/render`):**
   - **Cắt khoảng lặng tự động (`Jump-Cut Silence Trimmer`):** Phát hiện và cắt bỏ các đoạn ngập ngừng/im lặng (`silencedetect`) bằng code Python + `FFmpeg`.
   - **3 Bố cục Chuyển khung `9:16` Chuyên nghiệp:**
     - `blur_canvas_16x9`: Biến video ngang `16:9` thành Shorts `1080x1920` với nền mờ thẩm mỹ (`boxblur`) + khung chính sắc nét ở giữa.
     - `split_top_bottom`: Chia đôi màn hình trên/dưới (`1080x960` × 2: nửa trên video chính, nửa dưới B-roll chuyển động giữ chân người xem).
     - `center_crop`: Cắt khung dọc trung tâm `1080x1920`.
   - **Chuẩn hóa Âm lượng `-14 LUFS` (`loudnorm`) + Burn-in Karaoke `.ass` + Trích xuất `Thumbnail 9:16`**, đẩy thẳng sang `Final Review (G2)` & `YouTube Publish (G3)` với **`0` token AI**.
3. **Tích hợp Kho Video/Ảnh Dọc Miễn phí `Pexels Official API` (`wf-11` — `POST /api/v1/projects/{id}/stock-broll/fetch`):**
   - Tìm và tải trực tiếp tư liệu B-roll dọc `9:16` miễn phí bản quyền thương mại từ `Pexels API` (hoặc tạo clip dọc mẫu khi ở chế độ `fake` offline), tự động lưu vết `rights_basis="pexels_royalty_free"` và tên tác giả vào `media_assets`.

---

## 1. Tiêu chí nghiệm thu (`Gate G14`)

- [x] **AC-S14-01 (Zero-Token SRT/VTT Parser & Highlight Clipper):** `POST /api/v1/smart-edit/highlight-scan` phân tích tệp `.srt`/`.vtt` dài trong `< 50 ms`, không phát sinh bất kỳ bản ghi `provider_usage` tốn phí nào (`0` token), trả danh sách phân đoạn `[start_ms, end_ms]` xếp hạng theo điểm Hook kèm danh sách cue phụ đề chuẩn.
- [x] **AC-S14-02 (Real FFmpeg Jump-Cut Silence Trim + `16:9` Blur/Split `9:16` + `-14 LUFS`):** `POST /api/v1/projects/{id}/smart-edit/render` cắt thật khoảng lặng bằng `FFmpeg`, dựng video ngang `16:9` hoặc 2 clip `split_top_bottom` thành MP4 `1080x1920` H.264/AAC đạt `ffprobe` QA + ảnh `thumbnail.png` `1080x1920` mà không gọi LLM/Image/TTS API.
- [x] **AC-S14-03 (Pexels Licensed Stock B-Roll Fetch & Provenance):** `PexelsStockAdapter` tải tư liệu từ Pexels API (kiểm tra magic bytes MP4/PNG/JPEG, lưu `rights_basis="pexels_royalty_free"` và attribution vào `provenance`), khóa secret `pexels` một chiều trong `SecretStoreService`.
