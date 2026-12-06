# Kiến trúc kỹ thuật chi tiết -- Muse AI Content Creator

> **Tài liệu lịch sử V1.** Dùng để truy vết yêu cầu sản phẩm; kiến trúc Genfeed/Redis/Celery/Postiz bên dưới đã được [V4](ARCHITECTURE_V4.md) thay thế. Không coi các lựa chọn hạ tầng V1 là quyết định hiện hành.

## 1. Tổng quan kiến trúc

Chốt theo kiến trúc đã thống nhất: **Genfeed là Core Platform**; Muse AI
phát triển các module riêng gồm Research Engine, Content Strategy,
Faceless Video Engine và Analytics & Learning. Publishing Engine ưu tiên
tận dụng Genfeed; chỉ tích hợp Postiz nếu sau này cần mở rộng.

Kiến trúc chia thành hai khối:

-   **Genfeed Core:** quản lý người dùng, Brand Profile, nội dung,
    workflow, approval, tài khoản mạng xã hội và publishing.
-   **Muse AI Backend:** nghiên cứu thị trường, chiến lược nội dung,
    điều phối Agent, sản xuất video và phân tích hiệu suất.

Hai khối giao tiếp qua **REST API và Webhook**. Tác vụ chạy lâu được đưa
vào **Redis Queue**, không giữ HTTP request mở trong lúc research hoặc
render video.

Nguyên tắc thiết kế: không biến mỗi Agent thành một microservice ngay từ
đầu. Research, Strategy và Analytics có thể là các module/node trong
workflow LangGraph. Chỉ tách service khi có lý do về tải, tài nguyên
hoặc triển khai độc lập.

``` text
                         MUSE AI
                  Custom Content Operating System

       +-----------------------------------------------+
       |             GENFEED – CORE PLATFORM           |
       | Brand Profile | Content | Workflow | Approval |
       | Agent UI | REST API | Social Publishing       |
       +-----------------------------------------------+
                         | REST / Webhook
                         v
       +-----------------------------------------------+
       |                MUSE AI BACKEND                |
       | FastAPI | LangGraph | Domain Services         |
       +-----------------------------------------------+
             |             |             |
             v             v             v
       Research Engine  Content       Faceless Video
                       Strategy      Engine
             |             |             |
             +-------------+-------------+
                           |
                           v
                  Analytics & Learning
                           |
                           v
                  Strategy Optimization
```

## 2. Service, port và công nghệ

Các port dưới đây là đề xuất cho môi trường development. Port Genfeed
cần được xác nhận lại với phiên bản/compose file cụ thể trước khi triển
khai.

### 2.1. Genfeed Core

  ------------------------------------------------------------------------
  Service          Port đề xuất/được tài Giao tiếp        Vai trò
                                liệu nêu                  
  ---------------- --------------------- ---------------- ----------------
  Genfeed Web UI                  `3000` HTTP             Giao diện quản
                                                          lý

  Genfeed REST API                `3010` HTTP/JSON        Muse gọi để quản
                                                          lý nội dung

  Genfeed                         `3011` WebSocket        Realtime updates
  WebSocket                                               

  Genfeed Files                   `3012` HTTP nội bộ      Phục vụ file
                                                          media

  Genfeed Workers                 `3013` Nội bộ           Xử lý job của
                                                          Genfeed

  Genfeed MCP                     `3014` Streamable HTTP  AI Agent gọi
                                                          công cụ Genfeed

  Genfeed                         `5432` PostgreSQL       Database Genfeed
  PostgreSQL                             protocol         

  Genfeed Redis                   `6379` Redis protocol   Queue/cache nội
                                                          bộ
  ------------------------------------------------------------------------

Không mặc định expose Files, Workers, PostgreSQL hoặc Redis ra
host/Internet. Một số thành phần Genfeed có thể được đóng gói trong
container ứng dụng; cần kiểm tra Docker Compose của đúng phiên bản để
xác định port nào thực sự được publish.

### 2.2. Muse AI Backend

  ------------------------------------------------------------------------
  Service                   Port đề xuất Công nghệ        Trách nhiệm
  ---------------- --------------------- ---------------- ----------------
  Muse API Gateway                `8000` FastAPI          API trung tâm
                                                          cho Frontend

  Muse                   `8001` (nội bộ) LangGraph        Điều phối
  Orchestrator                                            workflow

  Research module          Module nội bộ Python           Trend, đối thủ,
                                                          chủ đề

  Strategy module          Module nội bộ Python + LLM     Chiến lược nội
                                                          dung

  Video API                Module nội bộ Python           Quản lý yêu cầu
                                                          sản xuất

  Analytics module         Module nội bộ Python           Phân tích hiệu
                                                          suất

  Celery Workers       Không public port Celery           Thực thi tác vụ
                                                          nền

  Video Render         Không public port FFmpeg           Render video
  Worker                                                  

  Muse Redis       `6380` trên host (nếu Redis            Queue riêng của
                                    cần)                  Muse

  Muse PostgreSQL  `5433` trên host (nếu PostgreSQL       Database riêng
                                    cần)                  của Muse

  MinIO API                       `9000` S3-compatible    Lưu media
                                         HTTP             

  MinIO Console                   `9001` HTTP             Quản trị object
                                                          storage
  ------------------------------------------------------------------------

Ban đầu Research, Strategy và Analytics nên chạy chung trong Muse
Backend. Video Render Worker có thể tách riêng vì render tiêu tốn
CPU/GPU và thời gian xử lý dài.

### 2.3. Kết nối dịch vụ bên ngoài

  Hệ thống                          Giao tiếp     Mục đích
  --------------------------------- ------------- -------------------------
  OpenRouter / OpenAI / Anthropic   HTTPS `443`   LLM
  Replicate / fal.ai                HTTPS `443`   Image/video generation
  ElevenLabs hoặc TTS provider      HTTPS `443`   Text-to-speech
  YouTube / TikTok / Meta APIs      HTTPS `443`   Publishing và analytics
  Google Trends / nguồn research    HTTPS `443`   Nghiên cứu xu hướng
  Telegram / Zalo nếu tích hợp      HTTPS `443`   Thông báo, tương tác

Các API bên ngoài được gọi qua HTTPS; không cần mở port riêng trên
server.

## 3. Giao tiếp giữa các module

Sử dụng bốn kiểu giao tiếp chính:

  -----------------------------------------------------------------------
  Kiểu                    Dùng khi nào?           Ví dụ
  ----------------------- ----------------------- -----------------------
  REST API                Gọi service và cần      Muse tạo nội dung nháp
                          response                trên Genfeed

  Webhook                 Hệ thống thông báo sự   Genfeed báo bài đã
                          kiện cho hệ thống khác  publish

  Redis Queue             Tác vụ lâu, chạy nền,   Research, render video
                          cần retry               

  Database                Lưu/truy vấn dữ liệu    Research history,
                          thuộc quyền sở hữu của  strategy
                          service                 
  -----------------------------------------------------------------------

### 3.1. Frontend → Muse API

Frontend Next.js gọi Muse API, không gọi trực tiếp từng Agent.

Ví dụ:

``` http
POST /api/v1/channels
Host: localhost:8000
Authorization: Bearer <token>
Content-Type: application/json
```

API contract đề xuất:

  Method   Endpoint                            Chức năng
  -------- ----------------------------------- ----------------------
  POST     `/api/v1/channels`                  Tạo kênh
  GET      `/api/v1/channels`                  Danh sách kênh
  POST     `/api/v1/research/run`              Chạy nghiên cứu
  GET      `/api/v1/research/{id}`             Lấy kết quả research
  POST     `/api/v1/strategies/generate`       Sinh chiến lược
  POST     `/api/v1/content/generate`          Bắt đầu tạo nội dung
  GET      `/api/v1/workflows/{id}`            Theo dõi workflow
  POST     `/api/v1/videos/render`             Yêu cầu render
  GET      `/api/v1/analytics/channels/{id}`   Analytics của kênh

Đây là endpoint thiết kế mới cho Muse, không phải endpoint có sẵn của
Genfeed.

### 3.2. Muse API → Genfeed API

Muse không truy cập trực tiếp database Genfeed. Muse gọi REST API
Genfeed với API key có scope phù hợp.

Ví dụ minh họa:

``` http
POST http://genfeed:3010/v1/post-groups
Authorization: Bearer <GENFEED_API_KEY>
Content-Type: application/json
Idempotency-Key: muse-content-123
```

Mục đích:

-   Tạo nội dung nháp.
-   Gắn nội dung vào Brand.
-   Tạo release cho nhiều nền tảng.
-   Đặt lịch đăng.
-   Kiểm tra trạng thái publishing.

Genfeed có API quản lý release group tại `/v1/post-groups`; cần kiểm tra
schema và payload thực tế theo tài liệu phiên bản đang dùng.

**Quy tắc sở hữu dữ liệu:** Genfeed quản lý nội dung và publishing chính
thức. Muse quản lý quá trình nghiên cứu, chiến lược, sản xuất và lưu ID
liên kết tới nội dung Genfeed.

### 3.3. Genfeed → Muse bằng Webhook

Ví dụ Genfeed thông báo một target đã publish:

``` http
POST http://muse-api:8000/api/v1/webhooks/genfeed
X-Genfeed-Event: target.published
X-Genfeed-Delivery: delivery-001
X-Genfeed-Signature: sha256=...
Content-Type: application/json
```

Payload minh họa:

``` json
{
  "event": "target.published",
  "eventId": "publish:target.published:release_123:target_123:published",
  "schemaVersion": 1,
  "target": {
    "platform": "youtube",
    "status": "published",
    "externalProviderId": "post_123",
    "url": "https://youtube.com/..."
  }
}
```

Muse cần:

1.  Kiểm tra chữ ký HMAC.
2.  Kiểm tra `eventId` đã xử lý chưa.
3.  Lưu trạng thái publishing.
4.  Đưa job thu thập analytics vào Redis Queue.

Webhook có thể được gửi lại khi lỗi; phía Muse phải xử lý idempotency để
tránh xử lý trùng.

### 3.4. Muse Agent → Redis Queue

Không để request tạo video chạy hàng phút hoặc hàng chục phút rồi mới
trả response.

``` text
Frontend
   |
   v
Muse API :8000
   |
   v
LangGraph Orchestrator
   |
   | enqueue task
   v
Redis Queue :6380
   |
   +----> Research Worker
   +----> Strategy Worker
   +----> Video Worker
   +----> Analytics Worker
```

Ví dụ Celery task:

``` python
job = create_video_task.delay(
    channel_id="channel_001",
    script_id="script_001"
)
```

API trả ngay:

``` json
{
  "workflow_id": "wf_001",
  "status": "queued"
}
```

Frontend dùng polling hoặc WebSocket để theo dõi:

``` http
GET /api/v1/workflows/wf_001
```

LangGraph quản lý luồng nghiệp vụ và checkpoint; Celery thực thi tác vụ
nền; database lưu trạng thái nghiệp vụ lâu dài. Redis Queue không thay
thế database.

## 4. Thiết kế từng module

### 4.1. Research Engine

**Vai trò:** nghiên cứu thị trường, xu hướng, đối thủ và đề xuất ý tưởng
nội dung.

``` text
Research Engine
     |
     +--> Trend Collector
     |       +--> Google Trends
     |       +--> YouTube Data API
     |       +--> TikTok/Instagram data providers
     |
     +--> Competitor Analyzer
     +--> Topic Analyzer
     +--> Opportunity Scorer
     +--> Research Report
```

Luồng xử lý:

1.  Nhận `channel_id` và lĩnh vực nghiên cứu.
2.  Lấy cấu hình kênh từ Muse Database.
3.  Thu thập dữ liệu từ các nguồn bên ngoài.
4.  Chuẩn hóa dữ liệu.
5.  Dùng LLM phân tích xu hướng.
6.  Chấm điểm chủ đề.
7.  Lưu kết quả.

Output minh họa:

``` json
{
  "channel_id": "channel_001",
  "topic": "AI automation",
  "trend_score": 91,
  "competition_score": 65,
  "opportunity_score": 88,
  "recommended_format": "short_video"
}
```

**Giao tiếp:** API nội bộ, HTTPS với nguồn bên ngoài, Redis Queue cho
research dài. Trước khi xây collector mới, cần audit xem Genfeed đã có
nguồn trend/ingestion nào tái sử dụng được để tránh thu thập trùng.

### 4.2. Content Strategy

**Vai trò:** quyết định kênh nên phát triển nội dung như thế nào.

``` text
Content Strategy
       |
       +--> Audience Analyzer
       +--> Content Pillar Manager
       +--> Content Calendar Planner
       +--> Topic Selector
       +--> Format Selector
       +--> KPI Planner
```

Ví dụ Content Pillars cho một kênh AI:

  Pillar              Tỷ trọng
  ----------------- ----------
  AI tools                 30%
  AI tutorials             30%
  AI news                  20%
  AI case studies          20%

Strategy Engine nhận:

-   Kết quả Research.
-   Brand Profile.
-   Đối tượng khán giả.
-   Analytics trước đó.
-   Mục tiêu phát triển kênh.

Output kế hoạch 30 ngày minh họa:

``` json
{
  "channel_id": "channel_001",
  "period": "2026-12",
  "content_plan": [
    {
      "topic": "5 AI tools for students",
      "format": "short_video",
      "pillar": "AI tools",
      "priority": 90
    }
  ]
}
```

Muse lưu chiến lược và kế hoạch trong database. Khi cần tạo bài, Muse
gọi Genfeed để tạo nội dung nháp hoặc workflow phù hợp.

### 4.3. Faceless Video Engine

Đây là module nên đầu tư nhiều vì quyết định chất lượng sản phẩm Muse
AI.

``` text
Faceless Video Engine
          |
          v
     Script Generator
          |
          v
     Script Reviewer
          |
          v
     Storyboard Generator
          |
          v
     Scene Planner
          |
          +--------------------+
          |                    |
          v                    v
     Voice Generator      Visual Generator
          |                    |
          v                    v
       TTS Audio           Images / B-roll
          |                    |
          +---------+----------+
                    |
                    v
              Video Editor
                    |
                    v
                  FFmpeg
                    |
                    v
              Quality Checker
                    |
                    v
               Final Video
```

  -----------------------------------------------------------------------
  Worker                  Nhiệm vụ                Công nghệ
  ----------------------- ----------------------- -----------------------
  Script Worker           Viết kịch bản           LLM

  Storyboard Worker       Chia cảnh               LLM

  Voice Worker            Tạo giọng đọc           ElevenLabs hoặc TTS
                                                  khác

  Visual Worker           Ảnh, video, B-roll      fal.ai, Replicate

  Subtitle Worker         Phụ đề, karaoke         Whisper / forced
                          captions                alignment

  Render Worker           Ghép video              FFmpeg

  QA Worker               Kiểm tra chất lượng     Python + vision model
  -----------------------------------------------------------------------

**Lưu trữ file:**

-   Video, audio, ảnh lưu trong MinIO.
-   Database chỉ lưu metadata và object key.
-   Redis chỉ truyền ID job, ID asset và thông tin cần thiết.
-   Worker lấy file từ MinIO, xử lý rồi lưu kết quả trở lại MinIO.

Ví dụ job:

``` json
{
  "job_id": "render_001",
  "project_id": "video_001",
  "assets": [
    "s3://muse-assets/audio/voice_001.mp3",
    "s3://muse-assets/images/scene_001.png"
  ],
  "output": "s3://muse-assets/videos/final_001.mp4"
}
```

Không truyền file video lớn qua REST API hoặc Redis.

### 4.4. Publishing Engine

**Quyết định:** tận dụng Genfeed trước, không viết lại hệ thống đăng bài
ngay từ đầu.

``` text
Muse Video Engine
       |
       v
Final Video + Metadata
       |
       v
Muse API
       |
       v
Genfeed REST API :3010
       |
       v
Content Draft / Release
       |
       v
Human Approval
       |
       v
Schedule Publishing
       |
       v
YouTube / TikTok / Instagram / Facebook
```

Muse chịu trách nhiệm:

-   Tạo video và caption.
-   Tạo hashtag theo chiến lược.
-   Chọn nền tảng phù hợp.
-   Đưa nội dung sang Genfeed.
-   Theo dõi trạng thái duyệt.

Genfeed chịu trách nhiệm:

-   Quản lý tài khoản mạng xã hội đã kết nối.
-   Quản lý release và lịch đăng.
-   Thực hiện publishing.
-   Trả trạng thái thành công hoặc thất bại.

Giữ Human Approval trong MVP. Chỉ tự động đăng sau khi đã có QA, giới
hạn nội dung và cơ chế dừng khẩn cấp. Connector tồn tại không có nghĩa
mọi tài khoản đều có quyền đăng mọi định dạng; phải kiểm tra OAuth
scope, quyền API và media constraints của từng nền tảng.

### 4.5. Analytics & Learning

**Vai trò:** biến Muse từ công cụ tạo nội dung thành hệ thống có thể cải
thiện chiến lược dựa trên kết quả.

``` text
Genfeed Published Post
          |
          v
    Genfeed Webhook
          |
          v
    Muse API :8000
          |
          v
    Analytics Queue
          |
          v
    Analytics Worker
          |
          +--> Collect Metrics
          +--> Performance Analyzer
          +--> Content Pattern Detector
          +--> Strategy Optimizer
          |
          v
    Update Content Strategy
```

Các chỉ số:

  Nhóm         Chỉ số
  ------------ -------------------------------
  Reach        Views, impressions, reach
  Engagement   Likes, comments, shares
  Retention    Average watch time, retention
  Growth       Followers gained
  Conversion   Clicks, leads nếu có
  Production   Chi phí, thời gian tạo video

Ví dụ:

``` json
{
  "post_id": "post_001",
  "platform": "youtube",
  "views": 25000,
  "likes": 1800,
  "comments": 230,
  "shares": 400,
  "avg_watch_time": 32.5
}
```

Analytics phân tích chủ đề, hook, thời lượng, khung giờ và loại nội dung
hiệu quả. Sau đó gửi insight cho Content Strategy để điều chỉnh kế hoạch
tiếp theo.

Không nên để Agent tự sửa chiến lược và tự đăng bài ngay lập tức. Ban
đầu hãy tạo đề xuất, ghi nhận kết quả và yêu cầu người quản lý duyệt.

## 5. Database design

Không dùng chung database nội bộ của Genfeed cho toàn bộ Muse. Genfeed
có schema và migration riêng; truy cập trực tiếp rồi sửa dữ liệu nội bộ
sẽ khiến nâng cấp Genfeed dễ lỗi.

Có thể dùng chung một PostgreSQL server nhưng tách database:

``` text
PostgreSQL Server
   |
   +---- Database: genfeed
   |       +---- Users / Organizations
   |       +---- Brands
   |       +---- Content / Releases
   |       +---- Credentials
   |       +---- Publishing
   |       +---- Workflow
   |
   +---- Database: muse
           +---- Channels
           +---- Research
           +---- Strategies
           +---- Video Projects
           +---- Assets Metadata
           +---- Analytics
           +---- Agent Runs
```

Hai database không tạo foreign key xuyên database. Liên kết bằng ID
thông qua API và bảng mapping.

### 5.1. Các bảng Muse đề xuất

  Bảng                     Chức năng
  ------------------------ -----------------------------------------
  `channels`               Thông tin từng kênh
  `channel_profiles`       Định vị, phong cách, đối tượng khán giả
  `content_pillars`        Nhóm chủ đề nội dung
  `research_runs`          Các lần chạy nghiên cứu
  `research_sources`       Nguồn dữ liệu nghiên cứu
  `research_findings`      Kết quả nghiên cứu
  `content_ideas`          Ý tưởng nội dung
  `content_strategies`     Chiến lược phát triển
  `content_calendar`       Lịch nội dung
  `content_scripts`        Kịch bản
  `video_projects`         Dự án video
  `video_scenes`           Các cảnh trong video
  `media_assets`           Metadata ảnh, audio, video
  `render_jobs`            Trạng thái render
  `genfeed_mappings`       Mapping ID giữa Muse và Genfeed
  `analytics_snapshots`    Số liệu từng thời điểm
  `performance_insights`   Nhận định hiệu suất
  `workflow_runs`          Các lần chạy workflow
  `agent_runs`             Lịch sử chạy Agent

Quan hệ logic:

``` text
Channel
  |
  +---- Research Runs
  |          +---- Research Findings
  |
  +---- Content Strategies
  |          +---- Content Ideas
  |                     +---- Content Scripts
  |                                +---- Video Projects
  |                                           +---- Video Scenes
  |                                           +---- Media Assets
  |
  +---- Analytics Snapshots
               +---- Performance Insights
```

Trong `genfeed_mappings`, lưu các liên kết:

``` text
muse_channel_id
genfeed_brand_id
muse_content_id
genfeed_post_group_id
genfeed_release_id
genfeed_target_id
```

## 6. Luồng xử lý end-to-end

``` text
1. Channel Trigger
   Scheduler kích hoạt pipeline cho từng channel.
        |
        v
2. Research
   Thu thập trend, phân tích đối thủ, đề xuất chủ đề.
        |
        v
3. Strategy
   Chọn chủ đề, định dạng, lịch đăng và KPI.
        |
        v
4. Content Production
   Script -> Storyboard -> Voice -> Visual -> Subtitle.
        |
        v
5. Rendering & QA
   FFmpeg render, kiểm tra âm thanh, hình ảnh, phụ đề.
        |
        v
6. Human Approval
   Người quản lý duyệt video và nội dung.
        |
        v
7. Publishing
   Tạo release, đặt lịch và đăng qua Genfeed.
        |
        v
8. Analytics
   Nhận webhook, thu thập số liệu hiệu suất.
        |
        v
9. Learning
   Đánh giá hiệu quả và cập nhật đề xuất chiến lược.
```

Workflow không nhất thiết phải chạy lại từ đầu khi một bước lỗi. Ví dụ
render lỗi thì retry bước render, không cần research và viết lại script.
LangGraph quản lý trạng thái/checkpoint; Celery thực thi task nền;
PostgreSQL lưu trạng thái nghiệp vụ lâu dài.

## 7. Docker Network và container communication

Đề xuất các network logic:

-   `frontend_net`: giao tiếp giữa frontend và API.
-   `backend_net`: backend, worker, database và queue.
-   `storage_net`: worker và object storage.

Trong Docker network, service gọi nhau bằng tên service/container, không
dùng `localhost`. Ví dụ Muse API gọi Genfeed bằng `http://genfeed:3010`;
`localhost` bên trong container chỉ trỏ về chính container đó.

``` text
                    INTERNET
                       |
                    HTTPS 443
                       |
                  NGINX / CADDY
                       |
                +------+------+
                |             |
             Frontend      API Gateway
             :3000          :8000
                |             |
                +------+------+
                       |
                  backend_net
                       |
          +------------+-------------+
          |            |             |
       Genfeed       Muse         Redis
       :3010         :8001        :6380
          |            |
       Genfeed     Research / Strategy
        DB          / Workers
                         |
                       MinIO
                       :9000
```

### Port mapping

          Port Host exposure         Mục đích
  ------------ --------------------- --------------------------------
           443 Public                HTTPS
          3000 Localhost trong dev   Genfeed UI
          3010 Localhost trong dev   Genfeed API
          3011 Localhost trong dev   Genfeed WebSocket
          3014 Localhost trong dev   Genfeed MCP
          8000 Localhost trong dev   Muse API
    8001--8005 Không public          Module nội bộ nếu tách service
          5432 Không public          Genfeed PostgreSQL
          5433 Không public          Muse PostgreSQL
          6380 Không public          Muse Redis
    9000--9001 Localhost trong dev   MinIO

Production chỉ nên public NGINX/Caddy ở port 443. Không expose
PostgreSQL, Redis, MinIO hoặc worker ra Internet.

## 8. Cấu trúc thư mục source code

Đề xuất monorepo cho phần Muse; Genfeed có thể được giữ ở repository
riêng hoặc fork riêng sau khi audit.

``` text
muse-ai/
|
+-- apps/
|   +-- web/                       # Next.js Muse Dashboard
|   |   +-- src/
|   |       +-- app/
|   |       +-- components/
|   |       +-- features/
|   |       +-- services/
|   |
|   +-- api/                       # FastAPI Gateway
|   |   +-- app/
|   |       +-- api/
|   |       +-- core/
|   |       +-- schemas/
|   |       +-- dependencies/
|   |       +-- main.py
|   |
|   +-- orchestrator/              # LangGraph
|   |   +-- graphs/
|   |   +-- nodes/
|   |   +-- state/
|   |   +-- checkpoints/
|   |   +-- workflows/
|   |
|   +-- workers/                   # Celery
|   |   +-- research/
|   |   +-- strategy/
|   |   +-- analytics/
|   |   +-- video/
|   |
|   +-- video-engine/
|       +-- script/
|       +-- storyboard/
|       +-- voice/
|       +-- visual/
|       +-- subtitle/
|       +-- render/
|       +-- quality/
|
+-- modules/
|   +-- research-engine/
|   +-- content-strategy/
|   +-- analytics-learning/
|   +-- genfeed-integration/
|
+-- packages/
|   +-- shared-schemas/
|   +-- shared-config/
|   +-- shared-utils/
|
+-- infrastructure/
|   +-- docker/
|   |   +-- docker-compose.yml
|   |   +-- Dockerfiles/
|   +-- nginx/
|   +-- monitoring/
|
+-- migrations/
+-- tests/
+-- scripts/
+-- .env.example
+-- README.md
```

Không nhét toàn bộ source Genfeed vào `modules/` rồi sửa trực tiếp mà
không kiểm soát version. Cần audit và quyết định
fork/submodule/repository riêng.

## 9. Công nghệ chính

  Layer                 Công nghệ
  --------------------- --------------------------------------
  Frontend              Next.js, React, TypeScript, Tailwind
  Core Platform         Genfeed -- Next.js, NestJS
  API                   Python, FastAPI
  Agent orchestration   LangGraph
  Background jobs       Celery
  Queue/cache           Redis
  Database              PostgreSQL, SQLAlchemy, Alembic
  Vector search         pgvector
  Media storage         MinIO / S3
  Video processing      FFmpeg
  AI models             OpenRouter, OpenAI, Anthropic
  TTS                   ElevenLabs hoặc provider khác
  Deployment            Docker Compose, NGINX
  Monitoring            Prometheus, Grafana, Sentry

## 10. Bảo mật và vận hành

  Thành phần           Yêu cầu
  -------------------- ---------------------------------------------
  API Gateway          JWT/session authentication, RBAC
  Genfeed API          API key có scope tối thiểu
  Social credentials   Mã hóa khi lưu, không trả về frontend
  Webhook              HMAC signature + idempotency
  Redis                Chỉ truy cập trong private network
  PostgreSQL           User riêng cho từng service
  MinIO                Bucket private, presigned URL có thời hạn
  Worker               Không chạy quyền root nếu không cần
  Publishing           Approval và audit log
  Logs                 Không ghi API key, access token hoặc secret

Cần backup an toàn các encryption key của Genfeed cùng dữ liệu
persistent. Mất key có thể khiến credentials đã lưu không giải mã được.

## 11. Roadmap triển khai

### Phase 1 -- Core Foundation

-   Chạy Genfeed local.
-   Audit source code, database và API.
-   Kết nối Muse FastAPI với Genfeed.
-   Thiết lập Muse PostgreSQL, Redis, MinIO.
-   Đồng bộ Brand Profile và Channel.

**Kết quả:** Muse và Genfeed giao tiếp được với nhau.

### Phase 2 -- Intelligence

-   Research Engine.
-   Content Strategy.
-   LangGraph orchestration.
-   Channel profile và content pillars.

**Kết quả:** Muse tự nghiên cứu và lập kế hoạch nội dung.

### Phase 3 -- Video Production

-   Script generation.
-   Storyboard.
-   TTS.
-   Image/B-roll.
-   Subtitle và FFmpeg.
-   Video QA.

**Kết quả:** Muse tự sản xuất được một video hoàn chỉnh.

### Phase 4 -- Publishing

-   Tích hợp Genfeed publishing.
-   Approval workflow.
-   Scheduling.
-   Webhook.
-   Retry và xử lý lỗi publish.

**Kết quả:** Một kênh chạy được từ ý tưởng đến đăng bài.

### Phase 5 -- Analytics & Learning

-   Thu thập số liệu.
-   Performance analysis.
-   Phân tích content patterns.
-   Đề xuất điều chỉnh chiến lược.

**Kết quả:** Muse có vòng lặp học từ hiệu suất nội dung.

### Phase 6 -- Scale

-   Multi-channel.
-   Multi-niche.
-   Worker scaling.
-   Cost optimization.
-   Monitoring và automated recovery.

**Kết quả:** Vận hành nhiều kênh độc lập.

## 12. Các quyết định kiến trúc đã chốt

  Thành phần            Quyết định
  --------------------- --------------------------------------
  Core Platform         Genfeed
  Backend riêng         FastAPI
  Agent orchestration   LangGraph
  Background jobs       Celery + Redis
  Database              PostgreSQL, tách DB Genfeed và Muse
  Media storage         MinIO
  Video engine          Python + FFmpeg
  Publishing            Genfeed API
  Module custom         Research, Strategy, Video, Analytics
  Communication         REST + Webhook + Queue
  Deployment ban đầu    Docker Compose

Muse AI không nên chỉ là một nhóm Agent gọi LLM cho nhau. Đây phải là hệ
thống workflow có trạng thái, dữ liệu, hàng đợi, retry, checkpoint, QA
và khả năng phục hồi khi lỗi.

## 13. Việc tiếp theo: audit Genfeed trước khi code

Trước khi bắt đầu Phase 1, cần audit repository thực tế để xác nhận:

1.  Cấu trúc source và các NestJS modules.
2.  Database schema và quan hệ Brand -- Content -- Release.
3.  API tạo nội dung, upload media và publishing.
4.  Workflow engine và Agent runtime.
5.  Webhook events và cơ chế authentication.
6.  Cách chạy source từ checkout để phát triển, thay vì chỉ chạy Docker
    image.

Tài liệu:

-   [Genfeed GitHub](https://github.com/GenFeedAi/genfeed.ai)
-   [Genfeed Docs](https://docs.genfeed.ai/)

**Khuyến nghị:** chưa viết Research Engine hay Video Engine ngay. Làm
Phase 1 trước: chạy được Genfeed + Muse API + PostgreSQL + Redis +
MinIO, sau đó mới xây các module AI. Như vậy sẽ tránh phải đập đi xây
lại khi tích hợp.
