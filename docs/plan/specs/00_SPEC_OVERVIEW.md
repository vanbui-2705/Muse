# Bản đồ tổng quan bộ Spec triển khai theo Vertical Slice

Trạng thái: **proposed, planning only** · Ngày cập nhật: 2026-12-05.
Phạm vi: Chia toàn bộ kế hoạch Muse AI V4 thành 6 bản đặc tả triển khai theo lát cắt dọc (`SPEC_00` → `SPEC_05`), giúp duyệt và nghiệm thu từng chặng đầu-cuối thay vì phải ghép thủ công giữa các tài liệu theo tầng ngang (`03`–`10`, `20`).
Nguồn quyết định liên quan: [ARCHITECTURE_V4.md](../../ARCHITECTURE_V4.md), [PRODUCT_REQUIREMENTS.md](../../PRODUCT_REQUIREMENTS.md), [11_IMPLEMENTATION_ROADMAP.md](../11_IMPLEMENTATION_ROADMAP.md), [12_TASK_BACKLOG.md](../12_TASK_BACKLOG.md), [19_CHANNEL_FIRST_PIPELINE.md](../19_CHANNEL_FIRST_PIPELINE.md).

---

## 1. Quan hệ giữa tài liệu tầng ngang và bộ Spec lát cắt dọc

- **Tài liệu tầng ngang (`docs/plan/01`–`14`, `19`, `20`):** Định nghĩa quy ước toàn cục cho kiến trúc, data dictionary SQLite, chuẩn REST API `/api/v1`, state machine, bảo mật/chi phí và chiến lược kiểm thử.
- **Bộ Spec lát cắt dọc (`docs/plan/specs/SPEC_00`–`SPEC_05`):** Gom đúng phần DB migration, domain rule, adapter, API endpoint, màn hình UI, kịch bản lỗi và bài test cần thiết để hoàn thành **một mốc giá trị người dùng nhìn thấy được (Release Gate)**. Không triển khai Spec sau khi Spec tiền điều kiện trên đường găng chưa qua cổng nghiệm thu.

```mermaid
flowchart LR
  S0["SPEC_00: Validation & Spikes (G0)"] --> S1["SPEC_01: Foundation & ChannelSkill (G1)"]
  S1 --> S2["SPEC_02: Topic, Script & Script Approval (G2-Part 1)"]
  S2 --> S3["SPEC_03: Assets, TTS, FFmpeg Render, QA & Export (G2 Gate)"]
  S3 --> S4["SPEC_04: Official YouTube Publish & Reconcile (G3 E2E Gate)"]
  S4 -. "Vòng nâng cấp P1" .-> S5["SPEC_05: Market Research, Strategy, Analytics & Learning (G4/G5)"]
```

---

## 2. Danh mục 6 Spec và ánh xạ Requirement / Backlog

| Spec | Gate / Phase | Backlog Tasks | Requirement IDs | Kết quả bàn giao người dùng kiểm tra được | Ước lượng công kỹ thuật |
|---|---|---|---|---|---|
| [SPEC_00](SPEC_00_VALIDATION_AND_SPIKES.md) | `G0` / Phase 0 | `P0-01`, `P0-02`, `P0-03` | Tiền điều kiện toàn bộ `P0` | Báo cáo xác minh FFmpeg/SQLite trên Windows, chốt LLM/TTS/media rights/budget, kiểm tra điều kiện YouTube OAuth/quota và khóa `ADR-04..07`. | 4–8 ngày |
| [SPEC_01](SPEC_01_FOUNDATION_AND_CHANNEL_SKILL.md) | `G1` / Phase 1 | `P0-04` → `P0-08` | `CH-01`, `CH-02`, `OP-01` (nền tảng) | Chạy local `Studio` + `Core` + `Worker`; lưu API key write-only ở `/settings`; tạo Kênh A, nhập ví dụ có quyền, phân tích `Channel DNA` (`observed` vs `inferred`), sửa & duyệt `ChannelSkill v1` bất biến; queue phục hồi sau restart. | 12–24 ngày |
| [SPEC_02](SPEC_02_SCRIPT_AND_STORYBOARD.md) | `G2` (Phần A) / Phase 2A | `P0-09`, `P0-10` | `CT-01`, `QA-01` (cổng script) | Tạo `VideoProject` gắn cứng `skill_version_id`; nhập `topic` → sinh/sửa `ScriptDraft`, storyboard, `claims/sources` và metadata theo revision; duyệt **Script Approval** (sửa script tự động hủy hiệu lực duyệt cũ). | 4–7 ngày |
| [SPEC_03](SPEC_03_PRODUCTION_RENDER_AND_QA.md) | `G2` (Technical & Provider Gate) / Phase 2B | `P0-11` → `P0-13` | `PR-01`, `QA-01`, `OP-01` | Sinh/nhập ảnh + `TTS` → đo duration bằng `ffprobe` → khóa `VideoManifest v1` → `FFmpeg` kết xuất MP4 `9:16` có tiếng/phụ đề → QA kỹ thuật & quyền/chi phí → sửa lẻ cảnh/metadata → **Final Approval** khớp `render_hash` + `metadata_revision` → **Export gói MP4**. | 10–20 ngày |
| [SPEC_04](SPEC_04_YOUTUBE_PUBLISHING.md) | `G3` (First End-to-End Release) / Phase 3 | `P0-14`, `P0-15` | `PU-01` | OAuth 2.0 kênh YouTube sở hữu; kiểm tra preflight & `final_approval`; resumable upload có `operation_key`; lưu `external_id`/link; xử lý `publish_unknown` và đối soát chống đăng trùng. | 5–12 ngày |
| [SPEC_05](SPEC_05_P1_INTELLIGENCE_AND_LEARNING.md) | `G4` & `G5` / Phase 4–5 (`P1`) | `P1-01` → `P1-05` | `RE-01`, `RE-02`, `ST-01`, `AN-01`, `LE-01` | Thu thập bằng chứng thị trường/đối thủ hợp lệ, chấm `Opportunity Score` có version, duyệt `StrategyVersion`/lịch, chụp `Analytics Snapshots` (`missing != 0`) và đề xuất cải tiến để người dùng duyệt lên `ChannelSkill v2`. | 14–28 ngày |
| [SPEC_06](SPEC_06_OPERATIONS_BACKUP_AND_TTS_ADAPTERS.md) | `G6` / Hardening | `OP-01`, `P0-11` mở rộng | `OP-01`, `PR-01` | Trung tâm `/operations` (lịch sử Job + Retry an toàn, sổ cái `provider_usage`, `audit_events`, sao lưu nhất quán `SQLite Online Backup` + verify checksum media, dọn rác tôn trọng lease, `/health` disk-free) & đa Adapter `TTS` (`Google Cloud TTS`, `OpenAI Speech`, `Windows SAPI5`). | 4–7 ngày |
| [SPEC_07](SPEC_07_SCHEDULING_CHANNEL_SYNC_AND_STUDIO_ROUTES.md) | `G7` / Polish | Mở rộng có kiểm soát `PU-01`, `PR-01`, `CH-01`, `AN-01` | `PU-01`, `PR-01`, `CH-01`, `AN-01` | Hẹn giờ xuất bản YouTube (`status.publishAt`), trộn nhạc nền bản quyền (`BGM` ducking bằng `FFmpeg`), đồng bộ video & chỉ số từ Kênh sở hữu (`videos.list`) và mở đủ các route `/operations`, `/research`, `/strategy`, `/calendar`, `/analytics`, `/recommendations`. | 4–8 ngày |

> *Ghi chú về ước lượng:* Tổng khoảng ước lượng của `SPEC_01..04` khớp đúng tổng ước lượng Phase 1–3 tại [11_IMPLEMENTATION_ROADMAP.md](../11_IMPLEMENTATION_ROADMAP.md) (`12–24` + `14–27` tách thành `4–7` & `10–20` + `5–12`), không bao gồm thời gian chờ xét duyệt tài khoản/OAuth bên ngoài.

---

## 3. Quy tắc nghiệm thu bắt buộc cho mọi Spec

1. **Chưa duyệt Plan thì chưa viết code:** Giai đoạn hiện tại chỉ duyệt tài liệu đặc tả; việc cài package, viết code hoặc gọi API trả phí chỉ bắt đầu khi người dùng giao rõ Spec tương ứng.
2. **Tách bạch Offline Fixture và Live Gate:** Mọi bài test tự động mặc định chạy offline với fake provider/fake API; các bài kiểm tra gọi `Meta Model API`, `TTS` thật (`G2 Provider`) hoặc upload YouTube thật (`G3`) phải có ủy quyền riêng, trần ngân sách rõ ràng và báo cáo kết quả tách riêng ([.claude/rules/testing.md](../../../.claude/rules/testing.md)).
3. **Không làm tắt qua cửa kiểm duyệt:** Không sinh media tốn phí trước khi qua `Script Approval` (`SPEC_02`); không gọi API đăng bài trước khi qua `Final Approval` khớp đúng `render_hash` và `metadata_revision` (`SPEC_03` → `SPEC_04`).
