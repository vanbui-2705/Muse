# Muse AI — kế hoạch triển khai V4

Trạng thái: **proposed, planning only** · 2026-11-30. Nguồn kiến trúc: [V4](../ARCHITECTURE_V4.md); nguồn sản phẩm: [requirements](../PRODUCT_REQUIREMENTS.md) và [luồng kênh đầu tiên](19_CHANNEL_FIRST_PIPELINE.md). Chưa có code ứng dụng, phép đo runtime, tài khoản provider hay lần publish được xác minh.

## Kết quả cần xây

Một người vận hành trên Muse Studio tạo kênh YouTube mình sở hữu, nhập ví dụ được phép phân tích, xem bằng chứng và duyệt `ChannelSkill` v1. Họ nhập topic, duyệt script, xem MP4 có giọng đọc/phụ đề, sửa và duyệt đúng bản cuối, rồi yêu cầu đăng qua API chính thức. **Export MP4 là technical gate; một lần đăng có platform ID/status được đối soát mới là end-to-end gate.** P1 bổ sung nghiên cứu thị trường, score, calendar, analytics và khuyến nghị cải thiện.

```mermaid
flowchart LR
  C[Owned channel] --> E[Authorized examples] --> S[Approved ChannelSkill]
  S --> T[Topic and script approval] --> V[Manifest, TTS, FFmpeg]
  V --> Q[QA and final approval] --> P[Official YouTube upload]
  P -. P1 .-> L[Analytics and learning]
```

## Quyết định áp dụng

Một first-party repo; React/Vite/TypeScript, FastAPI, một worker, SQLite WAL và media trên filesystem. Muse sở hữu domain, workflow, manifest và render orchestration; FFmpeg/ffprobe là công cụ media. Provider AI/TTS và YouTube đi qua adapter typed. Genfeed, Postiz, MoneyPrinterTurbo không tham gia runtime. Muse Code CLI là công cụ phát triển, không nằm trong web runtime. Xem ranh giới ở [03](03_SYSTEM_ARCHITECTURE.md).

## Cách đọc bộ plan

`01` truy vết V1→V4; `02` bằng chứng và thí nghiệm; `03`–`07` kiến trúc, module, data, API và workflow; `08`–`10` UI, vận hành và test; `11`–`12` thứ tự và task; `13` quyết định/rủi ro; `14` soát chéo. File `15`–`18` là audit/lịch sử, không làm phát sinh dependency; `19` là luồng sản phẩm ưu tiên; `20` đặc tả chi tiết tích hợp provider (`Meta Model API`, `TTS`, `YouTube`) và cơ chế giữ API key phía server; `21` nghiên cứu & thiết kế bộ Skill/Workflow khai báo theo 8 Use Case chính ([21](21_USECASE_SKILLS_AND_WORKFLOWS_RESEARCH.md)). Bộ đặc tả triển khai theo từng lát cắt dọc (`SPEC_00` → `SPEC_05`) nằm tại [specs/00_SPEC_OVERVIEW.md](specs/00_SPEC_OVERVIEW.md).

## Điều kiện trước code

Người dùng duyệt plan và xác nhận kênh A/đích YouTube; xác định nguồn ví dụ kênh hợp lệ, provider LLM/TTS/media cùng giới hạn chi phí; kiểm tra FFmpeg và SQLite trên máy đích; xác minh OAuth/quota/điều kiện upload. Phase 0 chỉ đọc tài liệu; smoke test có credential, chi phí hoặc publish thật là cổng riêng. Những việc chưa xác minh được ghi ở [02](02_TECHNICAL_VALIDATION.md) và [13](13_DECISIONS_AND_RISKS.md).
