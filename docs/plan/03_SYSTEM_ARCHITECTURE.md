# Kiến trúc hệ thống và cấu trúc repo dự kiến

Trạng thái: **proposed**. Nguồn quyết định: [V4](../ARCHITECTURE_V4.md). Các đường dẫn dưới đây là cấu trúc **đề xuất, chưa tạo**.

```mermaid
flowchart TD
  OP[Operator] --> UI[Muse Studio React/Vite :5173]
  UI --> API[FastAPI Muse Core :8000]
  API --> DB[(SQLite WAL)]
  API --> FS[(Managed media filesystem)]
  API --> JOB[Workflow/job records]
  JOB --> W[One local worker]
  W --> META[LLM/Image adapters]
  W --> TTS[TTS adapter]
  W --> F[FFmpeg/ffprobe]
  W --> YT[Official YouTube adapter]
  W --> DB
  W --> FS
```

## Ownership và chiều phụ thuộc

`api` nhận/validate HTTP và gọi application use case. `channels` sở hữu profile, ví dụ, observations và `ChannelSkill`; `content` sở hữu topic, script/storyboard/metadata revision và ràng buộc skill version; `production` sở hữu manifest, scene, asset, render, QA kỹ thuật; `approvals` sở hữu quyết định script/final; `publishing` sở hữu upload attempt/status/reconciliation; `workflow` sở hữu transition/job; `providers` chỉ adapter ngoài. P1 thêm `research`, `strategy`, `analytics`, `learning`. Domain không import FastAPI/SDK/SQLite/FFmpeg; application use case phối hợp domain và ports; infrastructure implement ports. `worker` gọi cùng use case và persistence, không là service domain thứ hai.

## Local topology và startup

UI `127.0.0.1:5173`, API `127.0.0.1:8000`, worker không port. Một SQLite file trên local disk với WAL; media ở thư mục managed, DB giữ metadata/path tương đối. Khởi động: kiểm tra config/secret source → migration độc quyền → API → worker claim/recover expired leases → UI. Một process duy nhất nhận vai trò scheduler khi P1 scheduling có mặt. Health/readiness kiểm tra DB và media root; provider lỗi làm giảm capability, không làm mất dữ liệu. Dev không yêu cầu Docker. Public/multi-user cần ADR riêng cho auth/isolation.

## Cấu trúc dự kiến

```text
muse-ai/
  apps/web/src/{features,components,api}/
  apps/api/muse/{api,application,domains,infrastructure,worker}/
  apps/api/migrations/
  tests/{domain,integration,media,e2e}/
  docs/{plan,adr}/
  storage/                 # local runtime, không commit
```

Đây là một repo và một backend deployable; không tạo `apps/orchestrator`, `apps/video-engine`, Genfeed checkout, Redis, MinIO hay Postiz. CLI Muse Code/Codex giúp viết code, không xử lý request sản phẩm. Ranh giới contract ở [04](04_MODULE_DESIGN.md), data ở [05](05_DATABASE_DESIGN.md), API ở [06](06_API_CONTRACTS.md).
