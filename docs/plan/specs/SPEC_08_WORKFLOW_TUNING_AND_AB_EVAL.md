# SPEC 08 — Trung tâm Tinh chỉnh `Workflow Pack` Có Phiên bản và Đánh giá So sánh A/B Offline (Gate G8)

Trạng thái: **implemented (`verified-runtime` local, 2026-12-07)** · Ngày cập nhật: 2026-12-07.
Phạm vi: Hiện thực hóa trực tiếp kiến trúc *"Cần cải tiến gì thì chỉ cần cải tiến Workflow"* từ [21_USECASE_SKILLS_AND_WORKFLOWS_RESEARCH.md](../21_USECASE_SKILLS_AND_WORKFLOWS_RESEARCH.md) ngay trong `Muse Core` và `Muse Studio`: xem danh mục 8 gói workflow (`wf-01..08`), lưu các phiên bản tham số tinh chỉnh an toàn (`workflow_tunable_versions` trong SQLite, không lộ raw system prompt ra public repo và không cho phép chèn shell command), và chạy **Bộ Đánh giá So sánh A/B (`Workflow A/B Eval Runner`)** trên tập chủ đề mẫu để đối chiếu điểm Rubric, độ khớp thời lượng tiếng Việt và chi phí ước tính giữa bản `Baseline` và bản `Candidate` trước khi áp dụng.
Requirements giải quyết: `CT-01`, `PR-01`, `OP-01` (nâng cao chất lượng đầu ra theo `docs/plan/21`).
Nguồn quyết định liên quan: [ARCHITECTURE_V4.md](../../ARCHITECTURE_V4.md), [21_USECASE_SKILLS_AND_WORKFLOWS_RESEARCH.md](../21_USECASE_SKILLS_AND_WORKFLOWS_RESEARCH.md).

---

## 1. Kết quả người dùng nhìn thấy được (User-Visible Outcome)

1. Tại màn hình **`/workflows`** trên `Muse Studio`:
   - Liệt kê toàn bộ 8 gói workflow (`wf-01` → `wf-08`) kèm `version`, mã băm `sha256` rút gọn, nguồn cấu hình (`disk_pack | builtin_default` + `db_override_vN`) và danh sách các tham số tinh chỉnh hợp lệ (`tunables` có kiểu dữ liệu rõ ràng).
   - Người vận hành có thể chỉnh các tham số nghiệp vụ an toàn (ví dụ: `vi_speaking_rate_wpm`, `min_rubric_pass_score`, `subtitle_max_words_per_cue`, `subtitle_max_chars_per_cue`, `max_audio_video_drift_ms`, `min_samples_for_medium_confidence`), lưu thành **phiên bản cấu hình mới (`version N+1`)** có ghi `audit_events` — và có thể **Rollback** về mặc định bất cứ lúc nào.
   - Bấm **Chạy Đánh Giá So Sánh A/B (`Run Offline Eval`)** cho một kênh đã duyệt `ChannelSkill` với danh sách `2–5` chủ đề thử nghiệm → hệ thống chạy song song cấu hình `Baseline` vs `Candidate`, chấm điểm theo Rubric 4 tiêu chí (`hook_retention`, `spoken_naturalness_vi`, `visual_voice_sync`, `claim_honesty`), tính độ lệch thời lượng đọc và chênh lệch chi phí token để bạn quyết định có kích hoạt bản tinh chỉnh mới hay không.

---

## 2. Dữ liệu bền vững & Rào chắn Bảo mật (`0008_workflow_tuning_and_assets_guard.sql`)

1. **`workflow_tunable_versions`:** `id TEXT PK`, `workflow_id TEXT`, `version INTEGER`, `status TEXT` (`active | retired`), `tunables_json TEXT`, `note TEXT`, `created_by TEXT`, `created_at TEXT` (`UNIQUE(workflow_id, version)`).
2. **`workflow_eval_runs`:** `id TEXT PK`, `workflow_id TEXT`, `channel_id TEXT FK`, `baseline_tunables_json TEXT`, `candidate_tunables_json TEXT`, `topics_json TEXT`, `results_json TEXT`, `recommendation TEXT`, `created_at TEXT`.
3. **Rào chắn an toàn (`validate_workflow_tunables`):**
   - Chỉ cho phép ghi đè đúng các khóa nằm trong allowlist `WorkflowPackLoader.DEFAULTS[workflow_id]` và kiểm tra chặt kiểu dữ liệu/khoảng giá trị số học (ví dụ `vi_speaking_rate_wpm` trong `[90, 220]`, `subtitle_max_words_per_cue` trong `[2, 12]`, `max_audio_video_drift_ms` trong `[100, 2000]`).
   - Từ chối `422 disallowed_tunable_key` nếu truyền khóa lạ hoặc chuỗi chứa ký tự điều khiển lệnh hệ thống.
   - Tuyệt đối không bao giờ trả nội dung văn bản raw system prompt trong `docs/plan/workflows/*.md` ra API/UI public (bảo toàn quyết định bảo mật `D-003`).

---

## 3. Tiêu chí nghiệm thu (`Gate G8`)

- [x] **AC-S8-01 (Allowlist & Range Validation):** Lưu `tunables` hợp lệ cho `wf-03` tạo `version 1` (`active`), tự động áp dụng vào `WorkflowPackLoader.load("wf-03-...")`; truyền khóa ngoài allowlist hoặc số ngoài ngưỡng an toàn bị chặn `422`.
- [x] **AC-S8-02 (Zero System Prompt Leakage):** `GET /api/v1/workflows` chỉ trả metadata (`workflow_id`, `version`, `sha256`, `tunables`, `override_version`), không lộ nội dung prompt Markdown nội bộ.
- [x] **AC-S8-03 (Offline A/B Eval Comparison):** `POST /api/v1/workflows/eval-runs` chạy so sánh `Baseline` vs `Candidate` trên tập chủ đề mẫu, lưu `workflow_eval_runs` và trả bảng điểm chi tiết từng chủ đề kèm kết luận gợi ý.
