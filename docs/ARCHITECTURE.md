# Kiến trúc X-Advisor

X-Advisor quản lý hội thoại tư vấn, dữ liệu sản phẩm, bản nháp và quyền gửi tin. Mô hình AI tạo đề xuất; tầng ứng dụng quyết định đề xuất nào được gửi tới người nào và trong điều kiện nào.

Tài liệu này tóm tắt kiến trúc đích trong [kế hoạch đầy đủ](PLAN.vi.md). Phiên bản khởi tạo của repo tập trung nền tảng offline. Các kết nối Zalo, AI thật, lưu trữ sản xuất và dashboard dưới đây là phạm vi phát triển, không phải tuyên bố đã triển khai. Xem [README](../README.md) để biết phạm vi mã và lệnh chạy hiện có.

## Ranh giới mô đun

| Mô đun | Trách nhiệm | Điều kiện phải giữ |
| --- | --- | --- |
| Channel adapter | Chuẩn hóa sự kiện và thao tác gửi của từng kênh. | Định danh, xác thực và chính sách Bot/OA riêng biệt. |
| Inbox và queue | Lưu bền vững, chống trùng, giao việc và phục hồi lease. | Sự kiện đã ACK phải có dữ liệu và job phục hồi được. |
| Conversation service | Lịch sử, version, snapshot và nhân viên tiếp quản. | Không dùng tên hiển thị để xác định người nhận. |
| Knowledge service | Tra SKU, giá, chính sách và đoạn tài liệu có nguồn. | Kiểm quyền, hiệu lực và revision trước khi sử dụng. |
| ModelAdapter và router | Chọn deployment đủ khả năng, quyền dữ liệu và ngân sách. | API, CLI và runtime local là các cách kết nối độc lập. |
| Workflow và validator | Tạo đề xuất, kiểm tra dữ kiện, hỏi lại hoặc chuyển người. | Nội dung từ khách và model không được ghi đè chính sách. |
| Approval và sender | Gắn duyệt với snapshot, quản lý outbox, kiểm tra trước gửi. | Model không có secret kênh hoặc quyền gọi sender trực tiếp. |
| Dashboard và audit | Hiển thị căn cứ, trạng thái gửi, chất lượng và sự cố. | Truy vết được quyết định mà không ghi bí mật vào log. |

## Luồng xử lý đích

```mermaid
flowchart TD
  A["Sự kiện từ kênh"] --> B["Xác thực và lưu inbox"]
  B --> C["Job theo hội thoại"]
  C --> D["Snapshot và dữ kiện được phép"]
  D --> E["ModelAdapter tạo đề xuất"]
  E --> F{"Validator và chính sách"}
  F -->|"Thiếu căn cứ"| G["Hỏi lại hoặc chuyển người"]
  F -->|"Cần duyệt"| H["Nhân viên duyệt snapshot"]
  F -->|"Đủ điều kiện tự gửi"| I["Outbox"]
  H --> I
  I --> J{"Kiểm tra cuối"}
  J -->|"Hợp lệ"| K["Sender và đối soát"]
  J -->|"Đã thay đổi"| L["Hủy hoặc tạo nháp mới"]
```

Webhook ghi bền vững rồi trả lời, không chờ suy luận. OA yêu cầu HTTP 200 trong tối đa 2 giây; mục tiêu nội bộ p95 dưới 500 ms là mục tiêu cần đo trên tải công bố. [S07]

## Hợp đồng dữ liệu

`ModelAdapter` dự kiến có `describe_capabilities`, `health`, `generate`, `cancel`; streaming tùy chọn. Request gồm nhiệm vụ, dữ kiện, schema, deadline, ngân sách và phạm vi công cụ. Response chuẩn hóa nội dung, structured output, tool calls, finish reason, refusal, usage, request ID và lỗi validation. Usage vắng phải được ghi là chưa xác định, không phải bằng 0.

`ReplyProposal` mang nội dung trả lời, intent, nguồn dữ kiện, sản phẩm, trường còn thiếu, risk flags và hành động đề xuất. `policy_decision` do code tính độc lập. Một đề xuất hợp lệ về JSON vẫn phải qua kiểm tra nghiệp vụ.

Khóa hội thoại gồm tenant, loại kênh, tài khoản kênh, ID hội thoại và ID khách. Approval gắn `draft_id`, hash nội dung, người nhận, tài khoản kênh, context version, knowledge revision, người duyệt và thời hạn. Tin mới, takeover hoặc dữ kiện quan trọng đổi làm bản cũ hết hiệu lực hoặc phải được kiểm lại.

## Giao nhận và phục hồi

Lưu quyết định và outbox trong cùng giao dịch. Chống trùng inbound theo ID nguồn; chống tạo lại cùng quyết định gửi bằng unique key của outbox. Queue có lease và dead-letter; khóa database không được giữ suốt lời gọi AI. Outbox vẫn cần xử lý sự kiện trùng và thứ tự. [S28]

Sender kiểm lại tương tác hợp lệ, trạng thái chặn hoặc yêu cầu dừng, cửa sổ gửi, version, người đang xử lý, ngân sách và kill switch. Phân biệt `pending`, `sending`, `sent`, `failed`, `delivery_unknown`, `cancelled`. Mất response sau khi gửi không chứng minh chưa gửi; chỉ retry khi connector có căn cứ phù hợp.

Sau restore, sender mặc định tắt đến khi đối soát lịch sử. Bản backup có thể thiếu các tin đã gửi sau mốc sao lưu. Không xả toàn bộ outbox cũ chỉ vì database đã khởi động lại.

## Lựa chọn triển khai

Kiến trúc đích dùng Python, FastAPI, PostgreSQL, pgvector, worker, React và Docker Compose trên Ubuntu. Bắt đầu với một ứng dụng phân mô đun và DB queue. Bản tham chiếu hiện tại có `Store` protocol với `InMemoryStore` và `SqliteStore` (một máy, thư viện chuẩn) chạy chung bộ contract test; adapter PostgreSQL là đề xuất tiếp theo và phải qua đúng bộ test đó. `SqliteStore` không thay thế kiến trúc đích: job và outbox đã có lease có fencing và dead-letter nhưng chỉ được thử trên một máy; chưa có lịch retry tự động, mã hóa lưu trữ, retention hay nhiều máy. `SKIP LOCKED` có thể phục vụ consumer bảng queue; lease, retry và index vẫn phải được xây dựng. [S29]

LiteLLM có thể nằm sau ModelAdapter; native adapter vẫn được phép khi cần khả năng riêng. Không âm thầm bỏ schema hoặc tham số công cụ không hỗ trợ. Redis, workflow engine riêng, Kubernetes và GPU chỉ bổ sung khi đo được nhu cầu. [S24], [S25]

X-Orchestra có thể cung cấp contract hoặc CLI runner sau audit; X-Working và social manager chỉ cung cấp dữ liệu qua connector có quyền rõ ràng. X-Advisor giữ độc lập lịch sử hội thoại, quyền khách và quyết định gửi.

## Đọc tiếp

- [Lộ trình và 23 nhóm công việc](ROADMAP.md).
- [Kết nối Zalo và AI](INTEGRATIONS.md).
- [Vận hành và xử lý sự cố](OPERATIONS.md).
- [Kế hoạch đầy đủ cùng 31 nguồn](PLAN.vi.md).


## Nguồn tham khảo

Các mã nguồn theo [danh mục đầy đủ trong kế hoạch](PLAN.vi.md#nguồn-tham-khảo-chính-thức), đối chiếu ngày 01/12/2026. Kiểm tra lại chính sách và giới hạn tại thời điểm tích hợp.

- [S07] Zalo OA giới thiệu webhook.
- [S24] LiteLLM routing.
- [S25] LiteLLM input parameters.
- [S28] AWS transactional outbox.
- [S29] PostgreSQL SELECT.

[S07]: https://docs.zaloplatforms.com/docs/OA/webhook/tong-quan
[S24]: https://docs.litellm.ai/docs/routing
[S25]: https://docs.litellm.ai/docs/completion/input
[S28]: https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html
[S29]: https://www.postgresql.org/docs/current/sql-select.html
