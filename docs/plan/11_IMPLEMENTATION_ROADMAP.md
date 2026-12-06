# Roadmap vertical slices và critical path

Trạng thái: **proposed**. Ước lượng dưới đây là **khoảng ngày công kỹ thuật**, giả định một người quen React/FastAPI, một định dạng Shorts, provider và tài khoản được cấp đúng hạn; không bao gồm thời gian chờ OAuth/duyệt API, mua media hoặc UX polish lớn. Không phải cam kết thời hạn. Task chi tiết ở [12](12_TASK_BACKLOG.md).

| Phase/gate | Deliverable và phụ thuộc | Khoảng ước lượng |
|---|---|---|
| 0 / G0 | Chốt nguồn ví dụ/quyền, Windows FFmpeg/SQLite, provider LLM/TTS/media, YouTube OAuth/quota; ADR và fixture plan | 4–8 ngày công, chờ account ngoài khoảng |
| 1 / G1 | Repo skeleton, API/UI/worker/SQLite migration; kênh A, example import, Channel DNA, versioned approved `ChannelSkill`; queue claim/restart | 12–24 ngày công |
| 2 / G2 | Topic→script/storyboard→script approval→asset/TTS→manifest→FFmpeg→QA/edit/final approval→MP4 export | 14–27 ngày công; phụ thuộc G1 và provider phù hợp |
| 3 / G3 | Official YouTube OAuth/upload/status/reconciliation, publish UI, live test được ủy quyền | 5–12 ngày công; phụ thuộc G2 provider và quyền API |
| 4 / G4, P1 | Research/competitor evidence, opportunity score, approved strategy/calendar | 8–16 ngày công |
| 5 / G5, P1 | Analytics snapshots, recommendations/experiments, human-approved skill/strategy revision | 6–12 ngày công |
| 6 / later | Scheduling, nền tảng khác, multi-channel/scale sau số đo và ADR | Chưa ước lượng vì phạm vi/API chưa xác minh |

**Critical path:** G0 provider/TTS/media/YouTube access → G1 channel/skill + durable workflow → G2 script/render/approval → G3 publish/reconcile. G4/G5 không chặn first end-to-end release. Có thể làm schema/API/UI contracts song song trên giấy, nhưng integration gate đi tuần tự. Nếu YouTube access bị chặn, dừng tại G2 technical fallback và giữ G3 là blocker, không đổi định nghĩa hoàn thành.

Mỗi slice phải có data migration, API/UI state, domain transition, failure/recovery test và bằng chứng nghiệm thu. Chỉ bắt đầu slice sau khi blocker trực tiếp được giải. Mọi migration sang PostgreSQL/broker/object storage cần số đo, ADR và compatibility plan; không nằm MVP.
