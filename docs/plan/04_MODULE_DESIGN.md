# Thiết kế module và typed contract

Trạng thái: **proposed**. Các tên contract là thiết kế, chưa có implementation. V4 giữ core độc lập SDK; chỉ adapter thực hiện I/O. Chủ sở hữu dữ liệu ở [05](05_DATABASE_DESIGN.md).

| Module | Input → output | Rule nằm trong Muse | I/O adapter |
|---|---|---|---|
| `channels` | Owned channel + authorized examples → observations/Channel DNA/skill draft | Gắn source/date/rights; quan sát khác suy luận; version skill, duyệt trước dùng | Import thủ công P0; official owned-channel API nếu xác minh |
| `content` | Approved skill version + topic → script/storyboard/claims/metadata | Validate schema, revision, source requirement, script approval invalidation | LLM typed adapter |
| `production` | Approved script + assets/audio → `VideoManifest`, MP4, QA report | Scene order/timing, path/size/duration bounds, provenance/checksum, approval invalidation | TTS/image adapters, FFmpeg/ffprobe |
| `approvals` | Exact revision/hash + operator action → audit decision | Script gate trước production; final gate trước publish; edit liên quan hủy hiệu lực | DB/time source |
| `publishing` | Final approval + owned account → attempt/status/external ID | Idempotency operation key, unknown outcome reconciliation, no duplicate retry | Official YouTube API/OAuth |
| `workflow` | Command + current state → transition/job/checkpoint | Atomic claim, lease, retry, cancel, deadline, restart; one render | SQLite/time/process ports |
| `providers` | Typed request → normalized result/error/usage | Capability/timeout/budget/rate-limit contract; không chọn model trong domain | SDK/HTTP cụ thể |
| `research`/`strategy` (P1) | Dated permitted evidence → findings/score/plan | Dedup; score theo weight version và missing-data; strategy duyệt/version | Official/user data, LLM trợ phân tích |
| `analytics`/`learning` (P1) | Authorized metrics → snapshots/recommendations | Không coi missing là zero; tuổi bài/cỡ mẫu/yếu tố nhiễu; không tự áp dụng | Official analytics API hoặc import |

## Contract đề xuất

```text
ChannelExampleInput(channel_id, source_type, source_ref, observed_at, rights_basis, metadata)
SkillDraft(channel_id, version, rules, evidence_refs[], inference_flags[])
ScriptDraft(project_id, skill_version_id, revision, scenes[], claims[], metadata)
VideoManifest(schema_version, project_id, script_revision_id, scene_order[], assets[], audio_cues[], subtitle_cues[], output_spec)
ProviderResult(output_ref, provider, model, usage, estimated_cost, provenance)
JobResult(job_id, output_refs[], checkpoint, error_code?)
PublishResult(attempt_id, state, external_id?, remote_url?, reconciliation_evidence?)
```

Pydantic xác thực payload biên; domain type/enum biểu diễn transition. LLM phải trả dữ liệu có schema rồi Muse kiểm tra tiếp; không nhận lệnh FFmpeg hoặc đường dẫn tùy ý từ model. Provider error chuẩn hóa `timeout|rate_limited|invalid_output|auth|budget|unavailable`; retry chỉ khi an toàn theo loại lỗi. `ProviderResult` không chứa raw secret.

## Thuật toán P1 dự kiến

Research: lấy nguồn cho phép → lưu snapshot gốc/URL/time → normalize field có đơn vị → dedup theo source key → ghi availability. Scoring: tính thành phần trend, fit, competition, feasibility trên thang/weight có version và giải thích; thiếu dữ liệu không được ngầm cho điểm trung tính. Strategy chọn content pillar/cadence dựa evidence và budget, cần approval. Learning so sánh cohort gần nhau theo tuổi bài, format, kênh và cỡ mẫu; kết luận chỉ là giả thuyết/experiment, không nhân quả và không tự sửa skill.
