# Đặc tả tích hợp Provider, Meta Model API và quản lý Secret Server-side

Trạng thái: **proposed** · Ngày cập nhật: 2026-12-05.
Phạm vi: Đặc tả chi tiết cách `Muse Core` và `Worker` kết nối `Meta Model API` (`Muse Spark`, `Muse Image`), `TTS`, `YouTube Data API v3`, cơ chế lưu trữ API key phía server, luồng cấu hình write-only từ màn hình `/settings` trên `Muse Studio`, kiểm soát trần chi phí và chuẩn hóa lỗi.
Nguồn quyết định liên quan: [ARCHITECTURE_V4.md](../ARCHITECTURE_V4.md), [02_TECHNICAL_VALIDATION.md](02_TECHNICAL_VALIDATION.md), [04_MODULE_DESIGN.md](04_MODULE_DESIGN.md), [05_DATABASE_DESIGN.md](05_DATABASE_DESIGN.md), [06_API_CONTRACTS.md](06_API_CONTRACTS.md), [08_UI_UX_SPEC.md](08_UI_UX_SPEC.md), [09_SECURITY_COST_OPERATIONS.md](09_SECURITY_COST_OPERATIONS.md), [13_DECISIONS_AND_RISKS.md](13_DECISIONS_AND_RISKS.md).
Giai đoạn áp dụng: xác minh tài liệu/tài khoản ở `P0-02`, `P0-03`; triển khai code ở `P0-04`, `P0-08`, `P0-11`, `P0-14` **chỉ sau khi bộ plan được duyệt và người dùng giao triển khai**. Chưa có thành phần nào dưới đây đạt `verified-runtime`.

---

## 1. Kiến trúc ranh giới: vì sao Web không gắn trực tiếp API

Theo [ARCHITECTURE_V4.md](../ARCHITECTURE_V4.md) (mục 3.1, 3.6, 6), trình duyệt chạy `Muse Studio` **không bao giờ** gọi thẳng `Meta Model API`, provider `TTS` hay `YouTube API`, và **không bao giờ** giữ API key/OAuth secret trong bundle JavaScript, biến `VITE_*`, `localStorage`, `sessionStorage` hay log trình duyệt.

```mermaid
flowchart LR
  subgraph Browser["Trình duyệt (127.0.0.1:5173)"]
    UI["Muse Studio (/settings, /projects)"]
  end

  subgraph Server["Muse Local Host (Server-side)"]
    API["FastAPI Muse Core (127.0.0.1:8000)"]
    SEC[("OS Secret Store / Env Vars")]
    DB[("SQLite WAL (settings, jobs, usage)")]
    W["Single Python Worker"]
    ADP["Typed Adapters (Meta / TTS / YouTube)"]
  end

  subgraph External["Official External APIs"]
    META["Meta Model API (api.meta.ai/v1)"]
    TTS["Validated TTS API"]
    YT["YouTube Data API v3"]
  end

  UI -- "1. PUT secret (write-only) / POST job" --> API
  API -- "2. Ghi/đọc trạng thái đỏ/xanh (không có secret)" --> DB
  API -- "3. Cất/kiểm tra tồn tại key" --> SEC
  W -- "4. Atomic claim job" --> DB
  W -- "5. Đọc key trong RAM lúc gọi" --> SEC
  W --> ADP
  ADP -- "Bearer token / OAuth" --> META
  ADP --> TTS
  ADP --> YT
```

### Quy tắc bất biến
- **Owner nghiệp vụ:** module `providers` sở hữu port giao tiếp và chuẩn hóa usage/error; `core/settings` sở hữu trạng thái cấu hình và đọc/ghi kho secret qua `SecretStorePort`. Domain `channels`, `content`, `production`, `publishing` không import SDK `openai`, `httpx` hay Google client.
- **Tách công cụ dev khỏi runtime:** `Muse Code CLI` chỉ phục vụ lập trình viên khi phát triển repo; backend của Muse AI gọi HTTP API trực tiếp qua adapter Python, không spawn CLI agent để phục vụ người dùng cuối ([ARCHITECTURE_V4.md](../ARCHITECTURE_V4.md)).

---

## 2. Cơ chế lưu trữ API Key và luồng `/settings` (Write-only)

### 2.1. Phân tách dữ liệu cấu hình và dữ liệu bí mật

| Loại dữ liệu | Ví dụ | Nơi lưu | Được trả về UI qua `GET`? |
|---|---|---|---|
| Cấu hình không bí mật | `default_llm_model`, `default_image_model`, `project_budget_minor`, `currency`, `data_mode` | Bảng `settings` trong SQLite ([05_DATABASE_DESIGN.md](05_DATABASE_DESIGN.md)) | Có |
| Bí mật (Provider API key, OAuth client secret, refresh/access token) | `MODEL_API_KEY`, `tts_api_key`, `youtube_refresh_token` | **Ngoài SQLite**: OS Secret Store (ví dụ Windows Credential Manager trên Windows) hoặc file mã hóa at-rest với master key ngoài DB; fallback cho dev local là biến môi trường tiến trình (`ADR-07`) | **Không bao giờ** (chỉ trả cờ `configured` và nguồn `source`) |

### 2.2. Thứ tự ưu tiên đọc Secret trên Server (`SecretStorePort`)
1. **Kho bí mật quản lý phía server (`secret_store`):** Nơi nhận giá trị khi người vận hành nhập key trên trang `/settings` của `Muse Studio`.
2. **Biến môi trường tiến trình (`env`):** Ví dụ `MODEL_API_KEY` (hoặc `MUSE_META_API_KEY`), `MUSE_TTS_API_KEY`, `MUSE_YOUTUBE_CLIENT_SECRET`. Nếu cấu hình qua `env` mà chưa bật kho ghi bền vững, trang `/settings` hiển thị `configured=true, source="env", writable=false` để người dùng biết key đang lấy từ môi trường máy chủ.

### 2.3. Hợp đồng API cho màn hình `/settings` (bổ sung vào `/api/v1`)

| Endpoint | Input | Output | Quy tắc bảo mật & lỗi |
|---|---|---|---|
| `GET /api/v1/settings/providers` | — | Danh sách provider (`meta`, `tts`, `youtube`) kèm `configured: bool`, `source: "secret_store"\|"env"\|"none"`, `writable: bool`, `models`, `verification_status: "unverified"\|"ok"\|"failed"`, `last_verified_at` | Không có trường nào chứa giá trị key hoặc tiền tố/hậu tố làm lộ bí mật ngắn. |
| `PUT /api/v1/settings/providers/{provider}/credentials` | `{"secret": "..."}` (JSON qua loopback, không qua query string) | `200 OK` với trạng thái provider đã cập nhật (`configured=true`, `verification_status="unverified"`) | Validate không rỗng, giới hạn độ dài; ghi `audit_events` với `action="credential_updated"` (không lưu `secret`); `409` nếu `writable=false`. |
| `DELETE /api/v1/settings/providers/{provider}/credentials` | — | `200 OK` (`configured=false` hoặc quay về `env` nếu biến môi trường còn đặt) | Thu hồi secret trong `secret_store`, ghi `audit_events` `action="credential_deleted"`. |
| `POST /api/v1/settings/providers/{provider}/verify` | `{"confirm_minimal_call": true}` | `200 OK` kết quả kiểm tra capability + bản ghi `provider_usage` nếu phát sinh token | Chỉ chạy khi người vận hành bấm kiểm tra; áp timeout ngắn (ví dụ 10–15s) và trần token tối thiểu. |
| `GET /api/v1/settings/budgets`, `PUT /api/v1/settings/budgets` | `per_project_minor`, `per_run_minor`, `currency`, `If-Match` | Cấu hình trần chi phí hiện hành | Tiền lưu dạng số nguyên minor units + `currency` (không dùng float); đổi trần ghi `audit_events`. |

---

## 3. Đặc tả Adapter `Meta Model API` (Ứng viên `ADR-04`)

### 3.1. Thông số kỹ thuật đã đối chiếu tài liệu (`verified-docs`, truy cập 2026-12-05)

| Hạng mục | Chi tiết từ tài liệu chính thức | Nguồn & mức bằng chứng | Ghi chú áp dụng trong Muse AI |
|---|---|---|---|
| Base URL & Auth | `https://api.meta.ai/v1`, header `Authorization: Bearer <MODEL_API_KEY>` | [Meta Quickstart](https://dev.meta.ai/docs/quickstart) (`verified-docs`, 2026-12-05) | Đặt `base_url` có cấu hình, mặc định `https://api.meta.ai/v1`; không cho UI truyền URL tùy ý để tránh SSRF. |
| Giao thức tương thích | Tương thích chuẩn OpenAI SDK (`/chat/completions`, Responses API, `/images/generations`, `/images/edits`) | [Meta Overview](https://dev.meta.ai/docs/overview), [Quickstart](https://dev.meta.ai/docs/quickstart) (`verified-docs`, 2026-12-05) | Có thể dùng package `openai` hoặc HTTP client có type bên trong `infrastructure/providers/meta_adapter.py`; ẩn hoàn toàn khỏi domain. |
| Ứng viên LLM | `muse-spark-1.3` (text/reasoning, cửa sổ ngữ cảnh công bố ~1M token); `muse-ember-1.0` (nhẹ/chi phí thấp); `muse-wonder-1.0` (tác vụ nặng) | [Meta Models](https://dev.meta.ai/docs/models) (`verified-docs`, 2026-12-05) | Ứng viên mặc định cho phân tích kênh & viết script là `muse-spark-1.3`; chất lượng tiếng Việt thực tế vẫn là `unknown` cho tới smoke test `P0-02`. |
| Structured Outputs | Hỗ trợ `response_format={"type": "json_schema", "json_schema": ...}`; **không hỗ trợ schema đệ quy** (trả `HTTP 400`); chỉ hỗ trợ `n=1` | Tài liệu `dev.meta.ai/docs` (`verified-docs`, 2026-12-05) | Mọi JSON schema truyền cho model (`SkillDraft`, `ScriptDraft`) phải làm phẳng, có độ sâu cố định; backend vẫn validate lại bằng Pydantic. |
| Ứng viên tạo ảnh tĩnh | `muse-image-1.0` qua `/v1/images/generations` (one-shot) hoặc Responses API (chỉnh sửa nhiều lượt) | [Meta Models](https://dev.meta.ai/docs/models) (`verified-docs`, 2026-12-05) | MVP dùng chế độ one-shot theo từng scene để dễ định giá, lưu provenance và retry độc lập từng cảnh. |
| Tạo video (`Muse Video`) | Mới có bài giới thiệu nghiên cứu/sản phẩm, chưa có tài liệu endpoint công khai được xác nhận cho dự án | [Muse Video blog](https://ai.meta.com/blog/introducing-muse-image-muse-video-msl/) (`unknown` cho API tích hợp) | **Không** đưa vào đường sản xuất P0; MP4 9:16 do Muse dựng từ ảnh/media hợp lệ + TTS + phụ đề qua `FFmpeg`. |
| Giá công bố & Chế độ dữ liệu | `Muse Spark` Standard: `\$1.25`/1M input, `\$4.25`/1M output; Contributor Mode (cho phép dùng dữ liệu cải thiện sản phẩm): `\$0.10`/1M input, `\$0.20`/1M output; `Muse Image`: `\$0.01`/ảnh | Tài liệu `dev.meta.ai/docs` (`verified-docs` tại 2026-12-05; giá thực tế tài khoản lúc tích hợp vẫn cần kiểm tra lại) | **Mặc định bắt buộc dùng Standard Mode** để không gửi nội dung kênh sở hữu vào chế độ huấn luyện/cải thiện sản phẩm nếu người vận hành chưa chủ động chọn. |

### 3.2. Hợp đồng Port nội bộ (`apps/api/muse/application/ports/providers.py` dự kiến)

```text
LlmStructuredRequest(
  correlation_id: str,
  task_kind: "channel_analysis" | "skill_proposal" | "script_generation" | "metadata_draft",
  model_id: str,                 # pin cụ thể, ví dụ "muse-spark-1.3"
  system_instructions: str,      # chỉ từ template do Muse kiểm soát
  untrusted_inputs: list[UntrustedDataBlock], # ví dụ kênh, topic, ghi chú ngoài
  output_schema_name: str,       # ánh xạ sang non-recursive JSON Schema
  max_output_tokens: int,
  timeout_seconds: float,
  budget_limit_minor: int
) -> ProviderResult[ParsedModelPayload]

ImageGenRequest(
  correlation_id: str,
  project_id: str,
  scene_sequence: int,
  model_id: str,                 # ví dụ "muse-image-1.0"
  prompt: str,                   # sinh từ storyboard + visual rules của ChannelSkill đã duyệt
  aspect_ratio: "9:16",
  timeout_seconds: float,
  budget_limit_minor: int
) -> ProviderResult[StoredAssetRef]
```

### 3.3. Chống Prompt Injection và kiểm tra đầu ra
1. Mọi văn bản từ ví dụ kênh, tiêu đề, mô tả hoặc transcript được đưa vào `untrusted_inputs` tách biệt với `system_instructions`, kèm rào chắn rõ: dữ liệu bên trong không được thay đổi quy tắc đầu ra hay trạng thái duyệt.
2. Adapter bật `json_schema` phẳng để giảm lỗi cú pháp, sau đó tầng application parse lại bằng `Pydantic` model nghiêm ngặt:
   - Từ chối nếu thiếu nguồn tham chiếu (`evidence_refs` / `claims`) nơi nghiệp vụ yêu cầu.
   - Không có bất kỳ trường nào cho phép model truyền tham số dòng lệnh `FFmpeg`, đường dẫn hệ thống tệp (`C:\...`, `../`) hay URL tải thực thi.
3. Với `ImageGenRequest`, ảnh tải về được kiểm tra kích thước tối đa, đọc magic bytes xác nhận đúng định dạng ảnh (`image/png`, `image/jpeg`, `image/webp`), ghi vào thư mục tạm → tính `sha256` → đổi tên nguyên tử sang thư mục quản lý `storage/assets/...` → tạo bản ghi `media_assets` với `rights_basis="provider_generated"` và `provenance_json` (gồm `provider`, `model_id`, `observed_at`, `prompt_sha256`).

---

## 4. Đặc tả các Provider còn lại (`TTS`, `Media`, `YouTube`)

| Port | Trạng thái hiện tại | Đầu vào → Đầu ra | Quy tắc bắt buộc & Fallback |
|---|---|---|---|
| `TtsPort` | Provider cụ thể còn `unknown` (chọn ở `P0-02`) | `text, language, voice_id, speaking_rate` → file audio managed (`WAV`/`MP3`/`AAC`) + `ProviderResult` | Kiểm tra quyền thương mại cho YouTube và chất lượng tiếng Việt trước khi chọn; sau khi sinh audio phải chạy `ffprobe` lấy `duration_ms` thực tế để khóa timeline/phụ đề ([07_WORKFLOW_AND_PRODUCTION.md](07_WORKFLOW_AND_PRODUCTION.md)). **Fallback offline:** người dùng upload bản thu âm có quyền sử dụng (`rights_basis="user_owned"`). |
| `MediaSourcePort` | Nguồn stock tự động còn `unknown` (`P0-02`) | Asset người dùng upload hoặc ảnh từ `ImageGenPort` → `media_assets` | Mọi asset dùng trong `VideoManifest` phải có `rights_basis` và `provenance_json`; thiếu quyền chặn `final_approval`. |
| `YouTubePublishPort` | Tài liệu API `verified-docs`; tài khoản/quota thực tế `unknown` (`P0-03`) | `approval_id` + file MP4 đã QA + metadata revision + OAuth account → `PublishResult` | OAuth 2.0 Authorization Code xử lý ở server, token lưu trong `SecretStorePort`. Dùng resumable upload ([YouTube guide](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol)); ghi `operation_key` trước khi gọi mạng; nếu timeout sau khi gửi dữ liệu thì chuyển `publish_unknown` để đối soát, tuyệt đối không tự gọi `videos.insert` lần hai ([07_WORKFLOW_AND_PRODUCTION.md](07_WORKFLOW_AND_PRODUCTION.md)). **Fallback kỹ thuật:** xuất gói MP4 + metadata JSON ra máy local (`G2` gate). |

---

## 5. Kiểm soát ngân sách (Budget Gate), Chuẩn hóa lỗi và Retry

### 5.1. Kiểm tra ngân sách trước và sau lời gọi
1. **Preflight trước khi gọi API trả phí:** tính chi phí ước tính tối đa của bước sắp chạy (`estimated_step_cost_minor`) dựa trên bảng đơn giá cấu hình hiện hành (cập nhật theo model ID đã pin). Nếu `project_spent_minor + estimated_step_cost_minor > project_budget_limit_minor` hoặc vượt `per_run_minor`, từ chối ngay với mã lỗi chuẩn `budget` (không gửi request ra ngoài).
2. **Ghi nhận sau lời gọi:** mọi lời gọi (kể cả lỗi sau khi provider đã tính usage hoặc retry nhiều lần trong một job) đều ghi vào bảng `provider_usage` với khóa duy nhất `(provider_call_id, unit, cost_kind)` (`estimated` hoặc `billed`, theo [05_DATABASE_DESIGN.md](05_DATABASE_DESIGN.md)). Retry bị giới hạn bởi `max_attempts` của job step nên không thể nhân chi phí vô hạn.

### 5.2. Bảng ánh xạ lỗi và chính sách Retry tại `providers`

| Tín hiệu từ Provider (ví dụ Meta / YouTube) | Mã lỗi chuẩn hóa Muse (`04`) | Có tự động Retry ở Worker? | Hành động hệ thống & hiển thị UI |
|---|---|---|---|
| `HTTP 401`, `HTTP 403` (sai/hết hạn API key, OAuth bị thu hồi) | `auth` | **Không** | Đánh dấu job `failed` (`last_error_code="auth"`), cập nhật `verification_status="failed"`, hướng dẫn kiểm tra lại `/settings` hoặc kết nối lại OAuth. |
| `HTTP 429` (vượt rate limit / quota) | `rate_limited` | **Có (hữu hạn)** | Chuyển job sang `retry_wait` với exponential backoff + jitter (tôn trọng header `Retry-After` nếu có); nếu là hết quota ngày của YouTube thì dừng retry và báo rõ lý do. |
| Chặn bởi trần chi phí nội bộ hoặc lỗi hết credit tài khoản | `budget` | **Không** | Dừng job trước side-effect tiếp theo; hiển thị chi phí đã dùng vs trần ngân sách trên project. |
| `HTTP 400` (sai tham số, schema đệ quy) hoặc JSON trả về trượt Pydantic validation | `invalid_output` | **Không** cho lỗi cấu hình `400`; tối đa **1 lần** nếu model sinh thiếu trường nghiệp vụ và còn ngân sách | Ghi structured log kèm `correlation_id` (không log secret); giữ nguyên revision cũ và các approval trước đó. |
| Quá hạn `timeout_seconds` của request | `timeout` | **Có (hữu hạn)** với LLM/TTS/Image (idempotent theo step); **Không tự retry mù** với YouTube upload đã bắt đầu | Với LLM/Image/TTS: retry trong trần `max_attempts`. Với YouTube upload: chuyển `attempt=unknown`, `project=publish_unknown` và yêu cầu bước đối soát. |
| `HTTP 500`, `HTTP 502`, `HTTP 503` (`service_overloaded`, `server_shutting_down`, lỗi tạm thời khi sinh ảnh) | `unavailable` | **Có (hữu hạn)** | Backoff + jitter (tôn trọng `Retry-After`); hết `max_attempts` thì dừng ở `failed`, dữ liệu local vẫn nguyên vẹn (degraded capability). |

---

## 6. Những điểm còn `unknown` và kế hoạch kiểm chứng (`P0-02`, `P0-03`, `ADR-07`)

Không giả định các mục dưới đây đã hoạt động cho tới khi chạy kiểm chứng được phép:

1. **Tài khoản, quyền sử dụng và chất lượng tiếng Việt của `Meta Model API` (`unknown` → kiểm tra ở `P0-02`):**
   - Cần xác nhận tài khoản của người vận hành tạo được `MODEL_API_KEY`, kiểm tra điều khoản thương mại hiện hành, xác nhận header/cấu hình giữ phiên ở **Standard Mode**, và chạy bộ prompt mẫu tiếng Việt cho `ChannelSkill` + `ScriptDraft` (sau khi người dùng cho phép dùng credential và chốt trần chi phí thử nghiệm).
   - *Tác động nếu không đạt:* thay `MetaAdapter` bằng adapter LLM khác (ví dụ OpenAI/Anthropic/Gemini API chính thức) mà không đổi domain contract `LlmStructuredRequest`.
2. **Lựa chọn Provider TTS tiếng Việt (`unknown` → kiểm tra ở `P0-02`):**
   - So sánh ít nhất 2 provider có API chính thức về độ tự nhiên tiếng Việt, quyền kiếm tiền YouTube, định dạng trả về, độ trễ và đơn giá/1.000 ký tự.
3. **Thư viện lưu Secret trên Windows (`ADR-07` `open` → chốt trước `P0-04`):**
   - Đối chiếu thư viện truy cập Windows Credential Manager (ví dụ `keyring` chỉ đọc/ghi local store) so với file mã hóa AEAD trên đĩa local; kiểm tra hành vi khi chạy cả tiến trình `API` và `Worker` dưới cùng user Windows.
4. **OAuth consent, hạn mức quota ngày và khả năng resume/reconcile của YouTube (`unknown` → kiểm tra ở `P0-03`):**
   - Đọc kỹ chi phí quota đơn vị của `videos.insert` (thường tốn nhiều điểm quota mỗi lần gọi) và cơ chế kiểm tra trạng thái phiên resumable upload (`session_ref`) trước khi thiết kế test live `G3`.

---

## 7. Tiêu chí nghiệm thu cho đặc tả này khi chuyển sang triển khai

- **AC-PRV-01 (Zero secret leakage):** Kiểm tra tự động trên code, response `/api/v1/settings/providers`, bảng SQLite, structured log và snapshot UI xác nhận chuỗi secret giả lập (`test-secret-marker`) không bao giờ xuất hiện ngoài `SecretStorePort`.
- **AC-PRV-02 (Schema & Prompt boundary):** Fake adapter trả về JSON sai kiểu, thiếu `evidence_refs`, hoặc chèn chuỗi lệnh `ffmpeg -i ...` / đường dẫn `..\..\secret` đều bị chặn tại biên validation trước khi ghi DB hay tạo `VideoManifest`.
- **AC-PRV-03 (Budget ceiling):** Khi `estimated_cost` vượt trần dự án, worker dừng bước gọi với mã `budget` và không phát sinh request HTTP tới provider.
- **AC-PRV-04 (Error normalization & Retry):** Bộ test tích hợp với fake HTTP server mô phỏng đủ `401`, `400`, `429` (kèm `Retry-After`), `503` và network timeout; xác nhận số lần gọi lại đúng chính sách và bảng `provider_usage` ghi nhận chính xác, không nhân đôi bản ghi cùng `provider_call_id`.
- **AC-PRV-05 (Tách biệt Offline vs Live):** Toàn bộ test mặc định chạy offline bằng fake adapter; bài smoke test gọi `Meta Model API` / `TTS` thật chỉ chạy khi bật cờ ủy quyền riêng và được báo cáo tách biệt theo quy tắc kiểm thử ([.claude/rules/testing.md](../../.claude/rules/testing.md)).
