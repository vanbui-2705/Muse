# Nghiên cứu & Thiết kế Bộ Skill / Workflow theo Use Case cho Muse AI

Trạng thái: **proposed (read-only research & architecture design)** · Ngày cập nhật: 2026-12-06.
Phạm vi: Khảo sát các chuẩn `Agent Skills` / `Declarative AI Workflows` hiện hành, rà soát Agent Marketplace, và thiết kế mô hình **tách toàn bộ quy trình nghiệp vụ của 8 Use Case chính thành các gói Workflow khai báo có phiên bản** (đi kèm bộ Skill cho AI Agent) — giúp việc cải tiến chất lượng đầu ra sau này chỉ cần sửa file Workflow mà không phải đập lại code lõi.
Nguồn quyết định liên quan: [AGENTS.md](../../AGENTS.md), [ARCHITECTURE_V4.md](../ARCHITECTURE_V4.md), [PRODUCT_REQUIREMENTS.md](../PRODUCT_REQUIREMENTS.md), [19_CHANNEL_FIRST_PIPELINE.md](19_CHANNEL_FIRST_PIPELINE.md), [20_PROVIDER_AND_SECRET_SPEC.md](20_PROVIDER_AND_SECRET_SPEC.md), [specs/00_SPEC_OVERVIEW.md](specs/00_SPEC_OVERVIEW.md).

---

## 1. Tóm tắt kết quả Research & Bảng Bằng chứng (`Evidence Register`)

| Khẳng định / Phát hiện | Nguồn kiểm chứng | Phiên bản / Ngày | Mức bằng chứng | Ảnh hưởng tới Muse AI | Bước tiếp theo |
|---|---|---|---|---|---|
| Chuẩn mở **Agent Skills** (`SKILL.md` + `references/` + `scripts/` + `assets/`) dùng cơ chế **Progressive Disclosure 3 tầng** (chỉ nạp `name` + `description` ~30–100 token lúc khởi động; chỉ đọc thân `SKILL.md` và `references/` khi kích hoạt) giúp gắn nhiều quy trình chuyên sâu mà không làm tràn ngữ cảnh Agent. | [Agent Skills Spec](https://agentskills.io) & tài liệu tích hợp `agy-customizations/docs/skills.md` của Antigravity | Truy cập 2026-12-06 | `verified-docs` | Chuẩn hóa thống nhất cách viết skill cho cả Antigravity (`.agents/skills/`) và Claude Code (`.claude/skills/`). | Áp dụng cho bộ Agent Skills hỗ trợ phát triển, đánh giá và tinh chỉnh workflow. |
| Antigravity hỗ trợ công cụ `run_workflow` chạy kịch bản Python điều phối nhiều Agent theo `phase`, `pipeline` (tuần tự), `parallel` (rẽ nhánh song song) với đầu ra khóa chặt bằng JSON `schema`. | Tài liệu built-in `run-workflow/SKILL.md` của Antigravity | Truy cập 2026-12-06 | `verified-docs` | Rất phù hợp để làm công cụ **Eval / A-B Test offline** khi bạn sửa một Workflow (chạy song song 3–5 topic mẫu so sánh bản Workflow cũ và mới). | Chỉ dùng cho Agent phát triển/đánh giá, **không** biến thành runtime phụ thuộc của web server `Muse Core`. |
| Với tác vụ sản xuất nội dung có quy trình rõ ràng, hai mẫu **Prompt Chaining** (tách bước nhỏ kèm chốt kiểm tra bằng code ở giữa) và **Evaluator–Optimizer** (1 bước sinh nháp + 1 bước chấm điểm theo Rubric để tự sửa) cho độ ổn định, dễ debug và kiểm soát chi phí tốt hơn nhiều so với việc thả một Agent tự do tự gọi tool vòng lặp mở. | [Anthropic — Building Effective Agents](https://www.anthropic.com/research/building-effective-agents) | Truy cập 2026-12-06 | `verified-docs` | Khớp hoàn toàn với định hướng V4 (không cần LangGraph phức tạp; chỉ cần runner đọc cấu hình bước tuần tự + chốt chặn Pydantic/Budget ở giữa). | Thiết kế các gói Workflow của Muse AI xoay quanh 2 mẫu này, giới hạn `max_refinements <= 1` để bảo vệ ngân sách. |
| Trên **Agent Marketplace** hiện tại chỉ có các plugin dịch vụ đám mây ngoài như `invideo`, `kling-ai`, `scriptivox`, `zapier`, `tavily`, `parallel`, `gemini-api`; **không có** skill/plugin nào phục vụ pipeline local-first `ChannelSkill → Shorts Script → VideoManifest → FFmpeg → Official YouTube Reconcile`. | Truy vấn `search_marketplace` với các từ khóa `youtube`, `video`, `ffmpeg`, `content`, `copywriting`, `fastapi`, `sqlite` | 2026-12-06 | `verified-docs` | Không cài thêm plugin SaaS ngoài tránh lệch baseline V4; Muse AI tự sở hữu bộ Workflow/Skill nội bộ đặt trong repo. | Tự định nghĩa bộ Workflow nghiệp vụ trong repo sản phẩm và bộ Agent Skills hỗ trợ trong `.agents/skills/`. |
| Trong repo hiện tại đã có `AGENTS.md`, bộ rule `.claude/rules/` + `.agents/rules/` và 3 skill quản trị phiên (`handoff`, `muse-research`, `muse-review`), nhưng **chưa có** bộ Workflow/Skill nghiệp vụ cho từng Use Case sản xuất nội dung. | Kiểm tra cây thư mục `.claude/skills/` và `.agents/skills/` trong repo | 2026-12-06 | `verified-source` | Nếu code thẳng `SPEC_01..05` mà nhúng cứng prompt/quy tắc vào file `.py` thì mỗi lần muốn nâng chất lượng kịch bản sẽ phải sửa code backend. | Bổ sung tầng **Declarative Workflow Packs** vào thiết kế trước khi triển khai `SPEC_01`. |
| Hiệu quả thực tế của từng bộ Rubric tiếng Việt (chấm Hook 3 giây, tốc độ đọc từ/phút, độ khớp hình–lời) trên model `muse-spark-1.3` và chi phí token tăng thêm khi bật 1 vòng tự phản biện (`Evaluator–Optimizer`). | Chưa chạy thực tế (đang ở giai đoạn planning) | — | `unknown` | Nếu vòng phản biện tốn gấp đôi token mà chất lượng tăng ít, cần cho phép tắt cờ `enable_critic_pass` ngay trong file workflow. | Đo thực nghiệm trong `SPEC_00` (`P0-02`) khi người dùng cấp quyền smoke test. |

---

## 2. Kiến trúc cốt lõi: Làm sao để "Cần cải tiến gì thì chỉ cần sửa Workflow"?

Để đạt đúng mục tiêu của bạn mà vẫn tuân thủ nghiêm ngặt [AGENTS.md](../../AGENTS.md) (*"`ChannelSkill` là dữ liệu khai báo có phiên bản, không phải code thực thi; Muse kiểm soát `VideoManifest` và mảng tham số `FFmpeg`, coi đầu ra LLM là dữ liệu không tin cậy"*), hệ thống cần tách bạch **3 phần độc lập**:

```mermaid
flowchart TB
  subgraph EditOften["1. Tầng Bạn Chỉnh Sửa Để Cải Tiến Chất Lượng (Không cần sửa code Python)"]
    WF["Use-Case Workflow Pack (workflows/wf-03-.../v1/)\n• workflow.yaml (các bước + cấu hình model)\n• prompts/*.md (cách lập luận từng bước)\n• rubrics/*.md (tiêu chí tự chấm điểm)\n• presets/*.yaml (thông số nhịp cắt, vùng phụ đề)"]
    CS["ChannelSkill đã duyệt (DB / JSON v1..vN)\n• Bản sắc riêng của Kênh A\n(khán giả, giọng điệu, từ cấm, công thức hook)"]
  end

  subgraph FixedCore["2. Tầng Đường Ray Cố Định (Muse Core Engine — Python/SQLite)"]
    RUN["Declarative Workflow Runner"]
    GUARD["Chốt chặn cứng bằng Code:\n• Budget Gate (trần tiền)\n• Pydantic Non-Recursive Schema\n• FFmpeg Safe Argv Builder\n• Human Approval & Reconcile"]
  end

  subgraph DevAgent["3. Tầng AI Agent Hỗ Trợ (Antigravity / Claude Code / Codex)"]
    ASKILL[".agents/skills/muse-workflow-*\nĐọc kết quả lỗi/QA -> Đề xuất sửa file trong workflows/\n-> Chạy Eval so sánh bản cũ vs bản mới"]
  end

  WF --> RUN
  CS --> RUN
  RUN --> GUARD
  ASKILL -. "Giúp bạn tinh chỉnh & test" .-> WF
```

### Phân biệt rõ 3 khái niệm để không bao giờ bị lẫn:
1. **`Use-Case Workflow Pack` (`workflows/wf-xx-.../`):** Dạy hệ thống **CÁCH LÀM một công việc chuyên môn** (ví dụ: *quy trình 4 bước để viết một kịch bản Shorts cuốn hút và tự rà soát lỗi*). Áp dụng chung cho mọi kênh. **Khi muốn AI làm nghề giỏi hơn → bạn sửa ở đây.**
2. **`ChannelSkill` (lưu theo từng kênh trong DB):** Định nghĩa **GU & RÀO CHẮN riêng của một kênh cụ thể** (ví dụ: *Kênh A nói chuyện điềm đạm cho dân văn phòng, cấm hứa hẹn làm giàu*). **Khi muốn đổi chất riêng của Kênh A → bạn sửa `ChannelSkill` trên UI Studio.**
3. **`Agent Skill` (`.agents/skills/<name>/SKILL.md`):** Dạy cho **con Agent lập trình/vận hành** (như Antigravity, Claude Code) cách đọc, kiểm thử, đánh giá và nâng cấp các `Workflow Pack` trên thay cho bạn!

> **Lưu ý kiến trúc quan trọng (ghi nhận bổ sung cho V4):** Việc thêm thư mục `workflows/` chứa file YAML/Markdown khai báo **không** thêm thư viện ngoài nặng nề (không dùng LangGraph), **không** cho phép file workflow chứa mã lệnh shell hay tham số `FFmpeg` thô, và mọi lần chạy job sẽ ghi lại `workflow_id` + `workflow_version` (cùng `sha256` của gói workflow) bên cạnh `skill_version_id` để truy vết 100%.

---

## 3. Cấu trúc chuẩn của một Gói Workflow theo Use Case (`workflows/<wf_id>/`)

Áp dụng đúng triết lý gọn nhẹ của chuẩn `Agent Skills` kết hợp cấu hình pipeline khai báo:

```text
workflows/
  wf-03-shorts-script-and-storyboard/
    workflow.yaml              # Khai báo phiên bản, input, thứ tự các bước, model tier, trần retry
    prompts/
      01_hook_candidates.md    # Bước 1: Sinh 3 phương án mở đầu 3 giây theo ChannelSkill
      02_scene_script.md       # Bước 2: Triển khai lời bình từng cảnh + bóc tách claims
      03_storyboard_visual.md  # Bước 3: Mô tả ý đồ hình ảnh dọc 9:16 khớp lời bình
    rubrics/
      script_quality_v1.md     # Bước 4 (Evaluator): Tự chấm điểm tốc độ đọc, độ gãy gọn, từ cấm
    presets/
      pacing_vi_shorts.yaml    # Hằng số nghiệp vụ dễ chỉnh: tốc độ đọc tiếng Việt ~135 từ/phút, 3-6s/cảnh
    examples/
      good_output_sample.json  # Few-shot mẫu chuẩn để neo định dạng và chất lượng cho LLM
```

**Vì sao cấu trúc này giúp cải tiến cực nhanh?**
- Thấy **3 giây đầu chưa đủ hút** → chỉ mở `prompts/01_hook_candidates.md` và `examples/good_output_sample.json` để sửa.
- Thấy **lời bình tiếng Việt bị dài hơn thời lượng video** → chỉ chỉnh hệ số `words_per_second_vi` trong `presets/pacing_vi_shorts.yaml` và ngưỡng kiểm tra ở `rubrics/script_quality_v1.md`.
- Thấy **tốn token quá cần thiết** → đổi `enable_evaluator_pass: false` hoặc hạ bước phụ xuống model nhẹ `muse-ember-1.0` ngay trong `workflow.yaml`!

---

## 4. Bản đồ đầy đủ 8 Use-Case Workflows của Muse AI (`P0` & `P1`)

### 4.1. Nhóm P0 — Hành trình từ Kênh A đến Đăng Video đầu tiên (`SPEC_01` → `SPEC_04`)

| Mã Workflow | Use Case & Spec gắn kết | Mẫu điều phối (`Pattern`) | Các bước bên trong Workflow | Những gì bạn có thể tinh chỉnh dễ dàng về sau |
|---|---|---|---|---|
| **`wf-01-channel-dna-extractor`** | **UC-01:** Phân tích ví dụ mẫu của kênh (`CH-01`, [SPEC_01](specs/SPEC_01_FOUNDATION_AND_CHANNEL_SKILL.md)) | **Prompt Chaining** (2 bước + chốt tách Fact/Inference) | `1. Extract Observed`: rút độ dài, cấu trúc tiêu đề, nhịp câu từ dữ liệu thật → `2. Infer Persona & Style`: suy luận tệp người xem/giọng văn kèm độ tin cậy → `3. Code Guard`: kiểm tra mọi suy luận đều gắn cờ `inferred` và có `example_id`. | Thêm/bớt chiều phân tích (ví dụ: phân tích kỹ hơn cách đặt câu hỏi tu từ, mật độ chuyển ý, cấu trúc CTA cuối bài). |
| **`wf-02-channel-skill-synthesizer`** | **UC-02:** Tổng hợp bản nháp `ChannelSkill` (`CH-02`, [SPEC_01](specs/SPEC_01_FOUNDATION_AND_CHANNEL_SKILL.md)) | **Generator–Evaluator** (1 vòng tự rà) | `1. Draft Skill`: gom kết quả `Channel DNA` thành JSON `ChannelSkill` → `2. Clarity Critic`: kiểm tra xem quy tắc sinh ra có bị chung chung (*"viết hấp dẫn"*) không, ép viết thành quy tắc đo được trước khi trình người duyệt. | Chỉnh độ chi tiết của bộ quy tắc mẫu cho từng ngách nội dung (giáo dục, tài chính, lịch sử, công nghệ...). |
| **`wf-03-shorts-script-and-storyboard`** | **UC-03:** Viết Script, Claims, Storyboard & Metadata nháp (`CT-01`, [SPEC_02](specs/SPEC_02_SCRIPT_AND_STORYBOARD.md)) | **Prompt Chaining + Evaluator–Optimizer** (`max_refinements: 1`) | `1. Hook Ideation`: tạo 3 câu mở đầu & chọn câu tốt nhất → `2. Script & Claims`: viết từng cảnh + tách câu chứa số liệu/sự kiện vào `claims` → `3. Storyboard & Metadata`: mô tả cảnh dọc `9:16` + tiêu đề/mô tả → `4. Rubric Check`: chấm nhịp độ, từ cấm của `ChannelSkill`, yêu cầu viết lại tối đa 1 lần nếu trượt ngưỡng. | **Trọng tâm cải tiến số 1:** công thức Hook, nhịp kể chuyện Shorts, tỷ lệ từ/giây tiếng Việt, cách lồng ghép CTA tự nhiên, độ khắt khe khi bắt lỗi claim thiếu nguồn. |
| **`wf-04-visual-and-voice-pack`** | **UC-04:** Chuyển thể Prompt tạo ảnh & Chuẩn hóa lời đọc `TTS` / Phụ đề (`PR-01`, [SPEC_03](specs/SPEC_03_PRODUCTION_RENDER_AND_QA.md)) | **Structured Transform + Deterministic Rules** | `1. Visual Prompt Expand`: ghép `visual_intent` của cảnh với `style_prompt_prefix` của kênh, loại bỏ yêu cầu vẽ chữ dài dễ lỗi trên ảnh AI → `2. TTS Text Normalizer`: đổi ký hiệu `%`, ngày tháng, số tiền, từ viết tắt sang chữ đọc tiếng Việt chuẩn → `3. Caption Chunker`: chia cụm phụ đề vừa tầm mắt (ví dụ 4–7 chữ/nhịp) trước khi ghép với `duration_ms` thực của `ffprobe`. | Tinh chỉnh phong cách ánh sáng/bố cục ảnh dọc `9:16`, từ điển đọc phát âm tiếng Việt/thuật ngữ tiếng Anh, số chữ tối đa mỗi khung phụ đề. |
| **`wf-05-render-and-qa-gate`** | **UC-05:** Dựng `VideoManifest`, Kết xuất `FFmpeg` & Đánh giá QA (`PR-01`, `QA-01`, [SPEC_03](specs/SPEC_03_PRODUCTION_RENDER_AND_QA.md)) | **Deterministic Preset Pipeline** *(Không cho LLM sinh lệnh)* | `1. Preset Load`: đọc thông số preset bố cục đã kiểm duyệt (tốc độ zoom nhẹ, cỡ chữ, lề vùng an toàn Shorts tránh bị UI YouTube đè) → `2. Build & Validate Manifest` → `3. Safe FFmpeg Render` → `4. ffprobe & Rights/Cost Checklist`: tổng hợp báo cáo QA 3 mặt cho người duyệt cuối. | Tinh chỉnh preset thẩm mỹ video (vị trí phụ đề, màu viền chữ, hiệu ứng chuyển cảnh nằm trong allowlist) và bộ câu hỏi nhắc kiểm duyệt của con người. |
| **`wf-06-publish-preflight-and-reconcile`** | **UC-06:** Kiểm tra trước đăng, Upload YouTube & Đối soát lỗi mạng (`PU-01`, [SPEC_04](specs/SPEC_04_YOUTUBE_PUBLISHING.md)) | **Deterministic Guard & Decision Tree** | `1. Preflight Check`: đối chiếu `render_hash`, `metadata_revision`, OAuth kênh A và định dạng hashtag/tiêu đề hợp lệ → `2. Resumable Upload` → `3. Reconcile Playbook`: cây xử lý từng mã HTTP (`308`, `200/201`, `404`, timeout) khi rơi vào `publish_unknown`. | Cập nhật giới hạn ký tự/thẻ `#Shorts`, quy tắc kiểm tra an toàn nội dung trước giờ đăng. |

### 4.2. Nhóm P1 — Vòng lặp Nghiên cứu & Tự hoàn thiện sau khi có Video đăng thật (`SPEC_05`)

| Mã Workflow | Use Case & Spec gắn kết | Mẫu điều phối (`Pattern`) | Các bước bên trong Workflow | Những gì bạn có thể tinh chỉnh dễ dàng về sau |
|---|---|---|---|---|
| **`wf-07-opportunity-research-and-scoring`** | **UC-07:** Chuẩn hóa dữ liệu thị trường, chấm `Opportunity Score` & lập lịch (`RE-01`, `RE-02`, `ST-01`, [SPEC_05](specs/SPEC_05_P1_INTELLIGENCE_AND_LEARNING.md)) | **Data Normalization + Weighted Rubric** | Chuẩn hóa dữ liệu hợp lệ → khử trùng lặp → tính điểm theo file trọng số `scoring_weights.yaml` (xử lý tường minh trường bị khuyết `missing`) → đề xuất danh sách chủ đề cho lịch đăng. | Điều chỉnh bộ trọng số ưu tiên theo từng thời kỳ của kênh (ví dụ tăng trọng số `audience_fit` hoặc `production_feasibility`). |
| **`wf-08-analytics-cohort-and-learning`** | **UC-08:** Phân tích `Analytics Snapshots` & Đề xuất nâng cấp `ChannelSkill` / Workflow (`AN-01`, `LE-01`, [SPEC_05](specs/SPEC_05_P1_INTELLIGENCE_AND_LEARNING.md)) | **Cohort Comparison + Evidence Synthesizer** | Gom nhóm các video cùng độ tuổi sau đăng (`48h`, `7d`) có xử lý `missing != 0` → so sánh nhóm hiệu quả cao/thấp theo loại Hook, độ dài, phiên bản `ChannelSkill` và phiên bản `wf-03` → sinh giả thuyết cải tiến để người vận hành duyệt mở bản nháp mới. | Đổi mốc tuổi bài đăng cần phân tích, cỡ mẫu tối thiểu để kết luận, và cách gợi ý cập nhật ngược lại cho `ChannelSkill v2` hoặc `wf-03`! |

---

## 5. Bộ Agent Skills đề xuất trong `.agents/skills/` (Dành cho AI Agent của bạn)

Bên cạnh 3 skill quản trị hiện có (`handoff`, `muse-research`, `muse-review`), khi bạn duyệt phương án này, ta sẽ trang bị thêm **4 Agent Skills chuyên biệt** theo chuẩn `SKILL.md` để mỗi khi bạn bảo *"Cải tiến cho tao workflow viết script"* hoặc *"Triển khai Spec 1"*, Agent tự nạp đúng quy trình chuẩn ra làm:

| Tên Agent Skill (`.agents/skills/<name>/SKILL.md`) | Khi nào Agent tự kích hoạt (`description` trigger) | Việc Agent thực hiện theo Skill này |
|---|---|---|
| **`muse-workflow-tuner`** | Khi người dùng yêu cầu tạo mới, chỉnh sửa hoặc cải tiến bất kỳ gói workflow nghiệp vụ nào trong `workflows/wf-01..08` (ví dụ: *"sửa lại cách viết hook"*, *"thêm bước kiểm tra claim"*). | 1. Đọc phiên bản hiện tại của `workflows/<wf_id>/`.<br>2. Nâng số `version` mới (không ghi đè làm mất lịch sử đối chiếu).<br>3. Kiểm tra bảo toàn rào chắn V4: JSON Schema đầu ra phẳng (không đệ quy cho `Meta Model API`), tách biến `untrusted_inputs` chống prompt injection, không vượt trần bước gọi gây đội chi phí, không chèn tham số shell/`FFmpeg` tự do. |
| **`muse-workflow-eval`** | Khi vừa sửa xong một Workflow hoặc `ChannelSkill` và cần kiểm tra xem bản mới có thực sự tốt hơn bản cũ không trước khi đưa vào dùng chính thức. | Dùng script đánh giá offline hoặc công cụ `run_workflow` (`parallel`) chạy thử cả bản `v_cũ` và `v_mới` trên cùng bộ 3–5 mẫu test (fixtures hoặc LLM thật khi được phép), chấm điểm theo `rubrics/*.md` và xuất bảng so sánh **Trước vs Sau + Chênh lệch Token/Chi phí** để bạn chốt duyệt. |
| **`muse-media-qa-runbook`** | Khi thiết kế/sửa preset trong `wf-05`, kiểm tra lỗi render `FFmpeg/ffprobe`, lỗi phụ đề tiếng Việt hoặc kiểm tra vùng hiển thị an toàn `9:16`. | Hướng dẫn từng bước kiểm tra mảng tham số `argv` an toàn, đọc thông số stream từ `ffprobe`, kiểm tra đồng bộ thời lượng audio–phụ đề và dọn file tạm trên Windows PowerShell. |
| **`muse-slice-builder`** | Khi người dùng chính thức giao triển khai code một lát cắt trong `docs/plan/specs/SPEC_00..05`. | Ép Agent đi đúng thứ tự kỷ luật của `AGENTS.md`: đọc đúng Spec được giao → liệt kê file sẽ chạm → viết migration + domain + workflow loader + adapter + test biên (offline trước) → tự gọi `muse-review` → báo cáo `handoff`. |

---

## 6. Tác động nhỏ cần đồng bộ vào Kế hoạch nếu bạn chốt hướng này

Hướng thiết kế này **giữ nguyên 100% kiến trúc local-first V4** (vẫn FastAPI, React, SQLite WAL, 1 Worker, FFmpeg, không thêm LangGraph/Redis/Docker), chỉ làm sạch hơn phần tổ chức bên trong bằng 3 điểm bổ sung nhỏ:
1. Thêm thư mục `workflows/` ở gốc repo dự kiến trong [03_SYSTEM_ARCHITECTURE.md](03_SYSTEM_ARCHITECTURE.md) (`muse-ai/workflows/wf-01..08/`).
2. Ghi thêm trường `workflow_id` và `workflow_version` (hoặc `workflow_sha256`) trong metadata của `workflow_runs` / `script_revisions` / `video_manifests` để mọi sản phẩm sinh ra đều biết chính xác nó dùng **bản `ChannelSkill` nào** VÀ **bản `Use-Case Workflow` nào**.
3. Sau khi bạn duyệt tài liệu này, có thể tạo trước khung 4 Agent Skills trong `.agents/skills/` (và `.claude/skills/` nếu muốn dùng chung cho cả Claude Code) + bộ khung mẫu `workflows/wf-01..06` ngay khi mở triển khai.

---

## 7. Câu hỏi để bạn chốt trước khi tạo file Skill / Workflow thực tế

1. Bạn có đồng ý mô hình tách đôi **`Use-Case Workflow Pack` (`workflows/wf-01..08` — dạy cách làm từng công việc, sửa trực tiếp bằng file YAML/Markdown)** + **`ChannelSkill` (bản sắc riêng từng kênh)** như trên không?
2. Về bộ Agent Skills (`.agents/skills/`), bạn có muốn mình tạo luôn 4 skill (`muse-workflow-tuner`, `muse-workflow-eval`, `muse-media-qa-runbook`, `muse-slice-builder`) dùng chung cho cả Antigravity và Claude Code ngay bây giờ không, hay chờ xong bước duyệt toàn bộ Plan?
