# Vận hành X-Advisor

Tài liệu này mô tả quy trình vận hành cần hoàn thiện trước pilot có gửi thật. Nền tảng khởi tạo là bản tham chiếu offline dùng bộ nhớ trong tiến trình, Python 3.11 trở lên và thư viện chuẩn; chưa có server FastAPI, database vận hành (chỉ có `SqliteStore` tham chiếu cho một máy) hoặc kết nối API thật. Xem [README](../README.md) để đối chiếu phạm vi bản hiện tại. Kết quả replay hoặc sender giả lập không chứng minh tài khoản Zalo đã được kết nối hay tin đã được giao.

## Bắt đầu với dữ liệu mẫu

Từ thư mục gốc repo:

```bash
PYTHONPATH=src python3 -m x_advisor demo
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Hai lệnh này dùng nền tảng offline; dữ liệu trong bộ nhớ không thay thế lưu trữ bền vững. `x-advisor demo --db <tệp>` chạy cùng luồng trên SQLite chỉ với dữ liệu demo và luôn để công tắc dừng gửi ở trạng thái bật khi kết thúc; lệnh từ chối tệp đã chứa tenant khác `demo`. Có thể cài editable theo hướng dẫn README để dùng entry point `x-advisor demo`.

1. Chạy lệnh kiểm thử và demo được công bố trong README bằng fixture không chứa dữ liệu khách thật.
2. Kiểm tra hội thoại, đề xuất, quyết định duyệt và trạng thái gửi giả lập có truy vết được.
3. Phát lại cùng sự kiện, thêm tin mới và thử takeover để kiểm tra bản nháp cũ không tiếp tục được gửi.
4. Ghi phạm vi đã kiểm chứng; không đổi trạng thái tích hợp thành production chỉ vì demo offline chạy thành công.

Không đưa API key, Bot Token, OA token hoặc phiên đăng nhập CLI vào fixture, repository và log. Cách cấu hình kết nối thật chỉ được bổ sung khi adapter tương ứng có kiểm thử và hướng dẫn riêng.

## Điều kiện mở pilot có người duyệt

| Điều kiện | Bằng chứng cần có |
| --- | --- |
| Kênh thật và đúng người nhận | Quyền tài khoản đã xác minh; test nhận/gửi trên danh sách thử được cho phép. |
| Dữ liệu nghiệp vụ | FAQ, SKU, giá và chính sách có chủ sở hữu, revision và hiệu lực. |
| Độ tin cậy | Dedupe, lease, outbox, timeout, takeover và trạng thái chưa xác định đã được kiểm tra. |
| Quyền duyệt | Approval gắn nội dung, người nhận, tài khoản, context version và thời hạn. |
| Vòng đời credential | Token được bảo vệ; OA có refresh nguyên tử và cảnh báo trước pilot. |
| Dữ liệu khách hàng | Có retention tối thiểu, đầu mối xử lý xóa và dừng dùng nguồn bị thu hồi. |
| Phục hồi | Backup đã restore thử; sender tắt cho tới khi đối soát hoàn tất. |
| Nhân sự | Có người duyệt, người trực sự cố và người chịu trách nhiệm dữ liệu. |

OA yêu cầu webhook trả HTTP 200 tối đa 2 giây và có thể vô hiệu hóa webhook lỗi kéo dài. Lưu inbox/job bền vững trước ACK, theo dõi trạng thái đăng ký và không chờ model trong request nhận sự kiện. [S07]

## Theo dõi mỗi ca vận hành

Dashboard đích phải cho thấy inbound, draft, handoff, số gửi, queue lag, timeout, lỗi credential, `delivery_unknown`, usage/chi phí và p50/p95. Theo dõi tỷ lệ người duyệt sửa theo nhóm nghiệp vụ và deployment. Ngưỡng cảnh báo được chốt sau baseline, không lấy một số mẫu làm SLA sản xuất.

Mỗi event cần liên kết tới conversation version, knowledge revision, model run, policy decision, approval và send attempt. Chỉ lưu dữ liệu cần truy vết. Bot API đặt token trong đường dẫn yêu cầu, vì vậy phải che đường dẫn nhạy cảm ở access log, error log và telemetry. [S11]

## Xử lý sự cố

| Sự cố | Hành động đầu tiên | Điều kiện tiếp tục |
| --- | --- | --- |
| Trả lời sai giá, sai người hoặc lộ dữ liệu | Dừng nhóm tự gửi bị ảnh hưởng, giữ bằng chứng tối thiểu và chuyển nhân viên. | Sửa nguồn hoặc logic, replay các ca liên quan, nghiệm thu lại. |
| Provider AI hết quota hoặc lỗi | Giữ job theo giới hạn retry/deadline; chỉ fallback sang deployment đã được phép. | Nguồn thay thế đáp ứng dữ liệu, khả năng, ngân sách và chất lượng. |
| Gửi bị timeout hoặc worker chết khi gửi | Chuyển sang `delivery_unknown`; không retry mù. | Có bằng chứng đối soát từ kênh hoặc người phụ trách xác nhận. |
| Nhân viên tiếp quản | Tăng version, hủy nháp/outbox chưa gửi và đặt trạng thái người xử lý. | Chỉ tiếp tục bot khi quyền xử lý được trả lại rõ ràng. |
| Token OA lỗi | Tạm dừng thao tác cần token, khóa tác vụ refresh và cảnh báo người vận hành. | Lưu thành công cặp token mới, xác minh quyền và thử lại có kiểm soát. |
| Webhook lỗi hoặc queue tăng | Giữ sự kiện đã lưu, xác định điểm nghẽn và kiểm tra đăng ký webhook. | Xử lý backlog theo version và cửa sổ gửi còn hiệu lực. |
| Khôi phục database | Giữ sender tắt và đối soát khoảng từ backup đến sự cố. | Không còn attempt mơ hồ bị coi nhầm là chưa gửi. |

OA access token có thời hạn 25 giờ; refresh token dùng một lần, thời hạn 3 tháng và đổi cặp token khi refresh. Chỉ một tác vụ giữ khóa refresh cho tài khoản; cập nhật cả cặp nguyên tử trong kho bí mật. Đây là điều kiện P0 nếu pilot chọn OA. [S08]

Sự kiện gửi từ công cụ chat quản trị OA có thể có `admin_id`, giúp phát hiện nhân viên tiếp quản ngoài dashboard. Cần kiểm thử cạnh tranh giữa sự kiện này và sender trên tài khoản thật. Kill switch không thu hồi được request đã được nền tảng nhận. [S12]

## Sao lưu `SqliteStore` (chế độ WAL)

`SqliteStore` chạy ở chế độ WAL nên dữ liệu mới nhất có thể còn nằm ở tệp `-wal` cạnh tệp chính. **Không sao lưu bằng cách chép riêng tệp `.sqlite3`**: bản chép có thể thiếu các giao dịch gần nhất hoặc hỏng. Dùng `backup_database`, an toàn khi có tiến trình khác đang ghi (API backup của SQLite), không bao giờ ghi đè bản sao lưu cũ và chỉ giữ lại bản đã qua kiểm tra toàn vẹn:

```python
from x_advisor import backup_database, restore_database

backup_database("x-advisor.sqlite3", "backup-2026-12-02.sqlite3")
```

Sao lưu trước mọi migration và theo lịch của đơn vị vận hành.

### Khôi phục (runbook MVP)

Bản sao lưu có thể thiếu các tin đã gửi sau thời điểm sao lưu. Vì vậy sau khi khôi phục **không được gửi gì cho tới khi đối soát lịch sử gửi với kênh**. `restore_database` làm điều đó thành một phần của thao tác khôi phục: nó kiểm tra bản sao lưu, sao chép sang tệp tạm, đưa schema lên bản hiện tại, bật kill switch, đặt cờ chờ đối soát, hủy mọi nháp chưa gửi, rồi mới đổi tên tệp tạm thành tệp đích. Tệp đích vì vậy không bao giờ xuất hiện mà thiếu chốt.

1. Dừng mọi worker và tiến trình đang mở cơ sở dữ liệu.
2. `restore_database("backup-2026-12-02.sqlite3", "x-advisor.sqlite3", replace=True)`. Không có `replace=True` thì lệnh từ chối ghi đè. Bản sao lưu hỏng, không phải cơ sở dữ liệu X-Advisor hoặc mới hơn phần mềm bị từ chối và tệp đích giữ nguyên.
3. Mở lại bằng `SqliteStore`. Mọi `dispatch_next` trả `paused`; mọi nháp đã duyệt trước đó đã bị hủy và entry outbox tương ứng sẽ bị hủy khi worker chạy, không gửi.
4. Với từng nháp `sending` hoặc `delivery_unknown`, so với kênh rồi `resolve_delivery` kèm bằng chứng.
5. Khi không còn gửi chưa rõ: `confirm_reconciled(operator_id, bằng chứng)`, sau đó `set_kill_switch(False)`. Trước bước 5, `set_kill_switch(False)` bị từ chối với `reconciliation_pending`.
6. `reconcile_outbox()` đóng các entry HELD mà nháp đã có kết quả; entry HELD vì vượt số lần lease và chưa từng gửi có thể `requeue_held_outbox(outbox_id, operator_id, expected_recipient=...)`; `expected_recipient` phải là người nhận của nháp, như `resolve_delivery`, nên vận hành viên của tenant khác không thả được entry của tenant này. Tin của khách mà pipeline đã hết lượt thử vì mô hình lỗi được chuyển người (`attempts_exhausted`), không để rơi vào dead-letter. Worker chết liên tục thì job vẫn vào dead-letter; chạy định kỳ `Pipeline.sweep_dead_jobs(now_ms)` để chuyển người các hội thoại đó (mỗi job được đóng khi xử lý nên quét lặp hay `resume` không chuyển người lại).

Khôi phục mới được diễn tập trên một máy bằng dữ liệu giả. Diễn tập định kỳ ở môi trường vận hành thật là điều kiện trước pilot.

## Chạy các thành phần offline

Mọi thứ dưới đây chạy trên dữ liệu giả và chỉ nghe loopback; đặt sau một proxy có TLS và đệm toàn bộ yêu cầu nếu cần lộ ra mạng.

- `WebhookReceiver` (`make_server`): xác thực qua kênh, ghi sự kiện và job rồi ACK; sự kiện không hỗ trợ được ACK và đếm trong `stats`, xung đột ID trả 200 và đếm `conflict`, lỗi kho trả 503 để kênh gửi lại.
- `ReviewConsole` (`make_console_server`): mỗi người duyệt có token và tập tenant; mọi duyệt mang đúng nội dung đã thấy; sửa nháp tạo revision mới và vô hiệu duyệt cũ. Truyền `OpsLog` và `clock` để ghi ai sửa, ai duyệt.
- `Pipeline.process_next`: chuyển một job thành nháp hoặc chuyển người; nháp không có nguồn chỉ là câu hỏi lại và vẫn cần người duyệt; không có đường tự gửi. Tin khách được coi là dữ liệu INTERNAL (D-015): deployment chỉ được phép dữ liệu public sẽ không nhận được tin. Gửi là bước riêng `Advisor.dispatch_next` sau khi người duyệt.
- `BudgetTracker`, `AuthFailureMonitor`, `credential_status`, `trace_draft`: xem docstring của `x_advisor.ops`.
- `evaluate_set`: chạy bộ tình huống, báo cáo dev và holdout riêng; chỉ số holdout mới là số đáng tin.

## Xóa và bảo vệ dữ liệu

Khi nhận yêu cầu thu hồi/xóa, dừng sử dụng dữ liệu liên quan rồi xử lý transcript, index, cache và tệp theo phạm vi khách. Theo dõi trạng thái hoàn tất và lỗi từng nơi. Backup có lịch hết hạn; restore không được làm sống lại dữ liệu đã thu hồi mà không áp quy trình xóa. Zalo có webhook thông báo yêu cầu quyền chủ thể dữ liệu. [S13]

Tri thức doanh nghiệp và trí nhớ cá nhân của chủ tài khoản có quyền truy cập khác nhau. Luồng tư vấn không tự động truy xuất toàn bộ repo, lịch sử cá nhân hoặc dữ liệu của khách khác.

## Mở tự gửi giới hạn

Chỉ mở sau khi đạt [các cổng nghiệm thu](ROADMAP.md): replay → quan sát → duyệt nháp → canary FAQ. Cấu hình được chứng nhận phải ghi rõ connector, deployment AI, nhóm nghiệp vụ và chế độ. Một lỗi nghiêm trọng đã xác minh làm dừng nhóm liên quan; thay model, prompt hoặc chính sách quan trọng phải đánh giá lại.


## Nguồn tham khảo

Các mã nguồn theo [danh mục đầy đủ trong kế hoạch](PLAN.vi.md#nguồn-tham-khảo-chính-thức), đối chiếu ngày 01/12/2026. Kiểm tra lại chính sách và giới hạn tại thời điểm tích hợp.

- [S07] Zalo OA giới thiệu webhook.
- [S08] Zalo OA xác thực và ủy quyền.
- [S11] Zalo Bot sendMessage.
- [S12] Zalo OA sự kiện gửi tin.
- [S13] Zalo OA quyền chủ thể dữ liệu.

[S07]: https://docs.zaloplatforms.com/docs/OA/webhook/tong-quan
[S08]: https://docs.zaloplatforms.com/docs/OA/bat-dau/xac-thuc-va-uy-quyen-cho-ung-dung-new
[S11]: https://docs.zaloplatforms.com/docs/BOT/apis/sendMessage
[S12]: https://docs.zaloplatforms.com/docs/OA/webhook/tin-nhan/su-kien-official-account-gui-tin-nhan-cho-nguoi-dung
[S13]: https://docs.zaloplatforms.com/docs/OA/webhook/quan-ly/su-kien-nguoi-dung-zalo-thuc-hien-quyen-chu-the-du-lieu
