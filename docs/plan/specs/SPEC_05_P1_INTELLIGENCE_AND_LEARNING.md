# SPEC 05 — Nghiên cứu Thị trường, Chiến lược, Analytics và Vòng lặp Học hỏi (Phase 4–5 / Gate G4 & G5 — P1)

Trạng thái: **implemented (verified-runtime offline across RE-01, RE-02, ST-01, AN-01, LE-01)** · Ngày cập nhật: 2026-12-06.
Phạm vi: Triển khai vòng lặp cải tiến liên tục (`P1-01` → `P1-05`) sau khi luồng tạo và đăng video đầu tiên cho Kênh A đã chạy ổn định: thu thập bằng chứng thị trường/đối thủ hợp pháp, chấm điểm cơ hội (`Opportunity Score`) giải thích được, quản lý phiên bản chiến lược & lịch đăng (`StrategyVersion` & `Calendar`), chụp chỉ số hiệu quả theo thời gian (`Analytics Snapshots`) và đề xuất thử nghiệm/cập nhật `ChannelSkill v2` có con người phê duyệt.
Requirements giải quyết: `RE-01`, `RE-02`, `ST-01`, `AN-01`, `LE-01`.
Nguồn quyết định liên quan: [ARCHITECTURE_V4.md](../../ARCHITECTURE_V4.md), [PRODUCT_REQUIREMENTS.md](../../PRODUCT_REQUIREMENTS.md), [04_MODULE_DESIGN.md](../04_MODULE_DESIGN.md), [05_DATABASE_DESIGN.md](../05_DATABASE_DESIGN.md), [11_IMPLEMENTATION_ROADMAP.md](../11_IMPLEMENTATION_ROADMAP.md), [12_TASK_BACKLOG.md](../12_TASK_BACKLOG.md).
Tiền điều kiện: Đạt `Gate G3` ([SPEC_04](SPEC_04_YOUTUBE_PUBLISHING.md)) và xác minh nguồn dữ liệu thị trường / quyền API `YouTube Analytics` hợp lệ. **Không triển khai bất kỳ phần nào của Spec này trước khi đóng xong đường găng `SPEC_01..04`.**
Ước lượng: **14–28 ngày công kỹ thuật** (`G4`: 8–16 ngày; `G5`: 6–12 ngày).

---

## 1. Kiến trúc Vòng lặp Nâng cấp P1

```mermaid
flowchart LR
  MKT["Nguồn dữ liệu công khai hợp lệ / Nhập tay"] --> RES["RE-01: Research Findings (dedup + provenance)"]
  RES --> SCORE["RE-02: Opportunity Score (versioned weights + confidence)"]
  SCORE --> STRAT["ST-01: StrategyVersion & Calendar (human approved)"]
  STRAT --> PROJ["Tạo VideoProject mới (SPEC_02..04)"]
  PROJ --> SNAP["AN-01: Analytics Snapshots (missing != 0)"]
  SNAP --> LEARN["LE-01: Learning Recommendations (cohort + confounders)"]
  LEARN -. "Người vận hành duyệt mở bản nháp mới" .-> SKILL["ChannelSkill v(N+1) / Strategy v(M+1)"]
```

---

## 2. Phần A — Market Intelligence, Opportunity Scoring & Strategy (`Gate G4`: `P1-01..03`)

### 2.1. Dữ liệu bền vững (`0005_p1_research_and_strategy.sql`)
Theo đúng [05_DATABASE_DESIGN.md](../05_DATABASE_DESIGN.md):
- `research_runs` (`id`, `channel_id`, `status`, `started_at`, `finished_at`).
- `research_findings` (`id`, `run_id`, `source_ref`, `observed_at`, `raw_json`, `normalized_json`, `availability`, `UNIQUE(run_id, source_ref)`).
- `strategy_versions` (`id`, `channel_id`, `version`, `status` (`draft|approved|retired`), `rules_json`, `approved_at`, `UNIQUE(channel_id, version)`).
- `calendar_entries` (`id`, `strategy_version_id`, `topic`, `planned_at`, `status` (`draft|approved|cancelled`)).

### 2.2. Quy tắc Nghiệp vụ (`domains/research` & `domains/strategy`)
1. **Chỉ thu thập dữ liệu được phép (`RE-01`):** Chỉ đọc từ API chính thức trong hạn mức điều khoản cho phép hoặc bộ dữ liệu/CSV do người vận hành nhập hợp lệ; không dùng kỹ thuật cào lén vi phạm ToS. Lưu nguyên bản `raw_json` bất biến kèm `observed_at` và `source_ref`, khử trùng lặp (`dedup`) theo khóa chuẩn hóa `(platform, external_item_id)` trước khi đưa vào chấm điểm.
2. **Công thức `Opportunity Score` giải thích được (`RE-02`):**
   - Mỗi lần chấm gắn với một `scoring_weights_version` cụ thể gồm 4–5 thành phần chuẩn hóa về thang `[0, 100]`: `audience_fit`, `recent_momentum`, `competition_gap`, `production_feasibility`.
   - **Xử lý thiếu dữ liệu tường minh:** Nếu một thành phần không có số đo (ví dụ không có dữ liệu tăng trưởng của nguồn nhập tay), hệ thống **không tự điền điểm trung bình 50 hay 0 ngầm**, mà đánh dấu thành phần đó `missing`, tính điểm trên phần trọng số hiện có và hạ mức `confidence` (`high → medium/low`) kèm lời giải thích hiển thị trên UI.
3. **Phiên bản Chiến lược & Rollback (`ST-01`):** `StrategyVersion` lưu các trụ cột nội dung (`content_pillars`), tần suất đăng mục tiêu (`cadence`), tỷ lệ phân bổ chủ đề và KPI theo dõi. Bản `approved` là bất biến; muốn quay lui chiến lược cũ thì tạo `version` mới sao chép quy tắc của bản cũ và bấm duyệt (giữ nguyên lịch sử kiểm toán). Từ một mục `calendar_entries` đã duyệt, người vận hành có thể bấm chuyển thẳng thành `VideoProject` ở `SPEC_02`.

---

## 3. Phần B — Performance Analytics & Learning Recommendations (`Gate G5`: `P1-04..05`)

### 3.1. Dữ liệu bền vững (`0006_p1_analytics_and_learning.sql`)
Theo đúng [05_DATABASE_DESIGN.md](../05_DATABASE_DESIGN.md):
- `analytics_snapshots`: `id`, `platform`, `external_post_id`, `metric_name` (`views | likes | comments | average_view_duration_sec | average_view_percentage | impressions_ctr`), `value TEXT?`, `unit`, `collected_at`, `source` (`youtube_data_api | youtube_analytics_api | manual_import`), `raw_json`, `availability` (`available | missing | error`), `error_code` (`UNIQUE(platform, external_post_id, metric_name, collected_at, source)`).
- `learning_recommendations`: `id`, `channel_id`, `evidence_json`, `confidence` (`low | medium | high`), `status` (`draft | reviewed | accepted | rejected`), `proposed_change_json`, `created_at`.

### 3.2. Quy tắc Nghiệp vụ (`domains/analytics` & `domains/learning`)
1. **Không bao giờ biến dữ liệu thiếu thành số `0` (`AN-01`):** Khi một metric chưa được API trả về (do độ trễ báo cáo của YouTube hoặc thiếu quyền scope), lưu `availability = "missing"` và `value = NULL`. Nếu lời gọi thu thập gặp lỗi mạng/quyền, lưu `availability = "error"` kèm `error_code`. Các biểu đồ và bộ tính trung bình bắt buộc loại các dòng `NULL` khỏi mẫu số và ghi rõ số lượng mẫu hợp lệ `n`.
2. **So sánh theo nhóm tương đồng & kiểm soát nhiễu (`LE-01`):**
   - Chỉ so sánh các video cùng kênh, cùng định dạng và **cùng cửa sổ tuổi bài đăng** (ví dụ so snapshot tại mốc `48h` hoặc `7 ngày` sau khi đăng, không lấy video vừa đăng 2 giờ so trực tiếp với video đã đăng 30 ngày).
   - Khi số lượng bài đăng trong nhóm còn nhỏ (ví dụ `n < 5` cho một kiểu hook), mọi nhận định bắt buộc gắn `confidence = "low"` và trình bày dưới dạng **giả thuyết thử nghiệm tiếp theo (`hypothesis / next experiment`)**, không khẳng định quan hệ nhân quả.
3. **Con người giữ quyền quyết định cuối cùng (`No Auto-Activation`):** Khi người vận hành bấm **Accept** một `learning_recommendations`, hệ thống **chỉ tạo ra một bản nháp `ChannelSkill` mới (`status = "draft"`) hoặc `StrategyVersion` mới (`status = "draft"`)** chứa phần thay đổi đề xuất kèm dẫn chứng; bản `approved` đang chạy vẫn giữ nguyên cho tới khi người vận hành tự kiểm tra và duyệt bản nháp mới.

---

## 4. Hợp đồng API & Màn hình `Muse Studio` cho P1

### 4.1. Các nhóm Endpoint mở thêm ở `/api/v1`
- **Research & Scoring:** `POST /channels/{id}/research-runs`, `GET /channels/{id}/findings`, `POST /channels/{id}/opportunity-scores`.
- **Strategy & Calendar:** `POST /channels/{id}/strategy-versions`, `POST /strategy-versions/{id}/approve`, `POST /strategy-versions/{id}/calendar-entries`, `POST /calendar-entries/{id}/create-project`.
- **Analytics & Learning:** `POST /channels/{id}/analytics-sync`, `GET /projects/{id}/analytics-snapshots`, `POST /channels/{id}/learning-runs`, `POST /recommendations/{id}/decision` (`accept_as_draft | reject`).

### 4.2. Các Route giao diện mở thêm trên `Muse Studio`
- `/research` (bảng bằng chứng có ngày lấy, nguồn, điểm thành phần và mức tự tin), `/strategy` & `/calendar` (soạn/duyệt chiến lược, lịch chủ đề và nút tạo project), `/analytics` (chuỗi thời gian chỉ số theo tuổi bài đăng, hiển thị rõ ô `Chưa có dữ liệu` thay vì `0`), `/recommendations` (danh sách đề xuất kèm dẫn chứng video cụ thể và nút *Tạo bản nháp Skill mới*).

---

## 5. Tiêu chí nghiệm thu (`Gate G4` & `Gate G5`)

- [x] **AC-S5-01 (`RE-01` — Dedup & Provenance):** Nhập hai lần cùng một nguồn video tham khảo trong một đợt research chỉ tạo 1 bản ghi chuẩn hóa và giữ đủ `source_ref` + `observed_at`; dữ liệu thiếu quyền/nguồn bị từ chối.
- [x] **AC-S5-02 (`RE-02` — Explainable Score & Missing Data):** Với đầu vào khuyết chỉ số tăng trưởng, bộ chấm điểm trả về bảng phân rã từng thành phần theo đúng `weights_version`, đánh dấu thành phần khuyết là `missing` và hạ `confidence`, không gán điểm ẩn.
- [x] **AC-S5-03 (`ST-01` — Strategy Versioning & Rollback):** Duyệt `StrategyVersion v1`, tạo `v2`, sau đó thực hiện rollback về quy tắc của `v1` bằng cách tạo và duyệt `v3`; các bản đã duyệt không bị sửa đè.
- [x] **AC-S5-04 (`AN-01` — `Missing != Zero`):** Khi API chỉ trả `views` mà chưa có `impressions_ctr`, DB lưu `impressions_ctr` với `value = NULL, availability = "missing"`, và hàm tổng hợp hiệu suất không tính bài đó là `0% CTR`.
- [x] **AC-S5-05 (`LE-01` — Cohort Age & No Auto-Activation):** Đề xuất học hỏi không gộp chung video mới đăng chưa đủ tuổi mẫu với video cũ mà không phân tầng; bấm chấp nhận đề xuất chỉ sinh `ChannelSkill` ở trạng thái `draft`, không tự đổi skill mặc định của kênh.
