# Lịch sử đề xuất MoneyPrinterTurbo làm nền phát triển

> **Quyết định lịch sử đã bị thay thế.** Theo [Architecture V4](../ARCHITECTURE_V4.md), MoneyPrinterTurbo không phải nền tảng, dependency runtime hay source được nhập vào Muse. Clone đã kiểm tra trước đây hiện không còn trong workspace; audit source chỉ còn là tư liệu lịch sử. Các mục “quyết định” và “bước tiếp theo” bên dưới không còn hiệu lực triển khai. Xem [14_PLAN_REVIEW.md](14_PLAN_REVIEW.md) để biết trạng thái hiện hành.

Ngày ghi nhận: 2026-11-29. Người dùng yêu cầu clone MoneyPrinterTurbo và phát triển Muse AI từ source đó. Đây là thay đổi định hướng so với baseline V3; không coi tài liệu V3 cũ là bằng chứng rằng MoneyPrinterTurbo đã được chọn làm core.

## Bằng chứng đã kiểm tra

| Nhận định | Bằng chứng | Mức xác minh |
|---|---|---|
| Source upstream chính thức đã được clone vào `upstream-moneyprinterturbo/` tại commit `349192015052bdc076b8534aa932d24c0f64fd5f` | `git rev-parse HEAD` trong thư mục clone; remote `https://github.com/harry0703/MoneyPrinterTurbo.git` | source local, chưa chạy |
| Package khai báo tên `mpt`, version `1.3.11`, Python `>=3.11`, CLI entry `mpt = app.launcher:main` | `upstream-moneyprinterturbo/pyproject.toml` mục `[project]` và `[project.scripts]` | source local, chưa cài |
| Repo khai báo license MIT | `upstream-moneyprinterturbo/LICENSE` và `pyproject.toml` | source local; cần rà soát license của dependency/media riêng |
| Có CLI, FastAPI, Streamlit WebUI, dịch vụ video/voice/material/subtitle và test | `upstream-moneyprinterturbo/{cli.py,app/,webui/,test/}` | source local; chưa xác nhận từng chức năng bằng runtime |
| V3 trước đây chỉ đặt MoneyPrinterTurbo là adapter tùy chọn | `docs/ARCHITECTURE_V3.md:26,33,54`; `AGENTS.md:14` | tài liệu nội bộ |

## Quyết định tại thời điểm 2026-11-29 trước V4 (đã hủy)

Sử dụng clone MoneyPrinterTurbo làm **source xuất phát cho phần sản xuất video/CLI** theo yêu cầu mới. Giữ nguyên lịch sử upstream trong clone để so sánh diff và cập nhật có kiểm soát. Chưa gộp nguyên hệ thống nghiên cứu, chiến lược, phê duyệt, xuất bản và analytics vào `app/services/task.py`; các phần đó cần module Muse riêng, có state bền vững và interface rõ. Việc dùng source MPT không tự động xác nhận MPT đáp ứng mọi yêu cầu của Muse AI.

## Điểm cần tái cấu trúc sau khi có test baseline

1. Giữ `cli.py`, WebUI và HTTP hiện hữu hoạt động; đặt smoke tests cho entry point và một render local không dùng API trả phí trước khi di chuyển mã.
2. Tách orchestration khỏi `app/services/task.py` theo các bước có thể kiểm thử: tạo script, voice, tìm media, subtitle, render, QA. Mỗi bước nhận input đã chuẩn hóa và trả artifact/progress/error có type; không để UI hay HTTP trực tiếp quyết định workflow.
3. Đưa adapter provider vào nhóm rõ ràng theo năng lực (LLM, voice, media, render, publish), nhưng chỉ di chuyển từng nhóm khi đã cập nhật import/test tương ứng. Tránh tạo lớp trống hoặc wrapper chỉ chuyển tiếp.
4. Tách trạng thái job bền vững của Muse khỏi state/task manager trong MPT. SQLite WAL, atomic claim, lease và restart recovery là yêu cầu mới của Muse; tính năng tương tự trong MPT phải được kiểm tra trước khi tái sử dụng.
5. Giữ `app/` của upstream có thể chạy trong quá trình chuyển tiếp. Đưa chức năng Muse vào package riêng trong cùng repo, với dependency hướng về contract sản xuất video; không sao chép code MPT lần thứ hai.

## Chưa xác minh

- Chưa cài dependency hoặc render; chưa kết luận Windows compatibility hoặc khả năng chạy offline hoàn toàn. Đã thử `py -3 -m pytest test/services/test_config.py -q` trên Python 3.12 hiện có: test dừng ở collection vì thiếu `loguru` (dependency chưa cài), nên chưa có baseline pass/fail về hành vi ứng dụng.
- Chưa xác minh các provider nào cần credentials, phí, quota hoặc quyền sử dụng media.
- Chưa chọn cấu trúc đích chi tiết cho toàn Muse vì baseline V3 cần sửa để phản ánh quyết định dùng source MPT. Không đổi tên/move hàng loạt 538 file trước khi có test baseline.

## Bước tiếp theo đã đề xuất trước V4 (không còn hiệu lực)

Kiểm tra test hiện hữu, lệnh khởi động CLI và một luồng render miễn phí/local; ghi kết quả. Sau đó chọn một seam đầu tiên ở orchestration, di chuyển có test và giữ CLI/HTTP/WebUI tương thích. Cập nhật V3 trong một quyết định kiến trúc chính thức trước khi xây các module Muse còn lại.
