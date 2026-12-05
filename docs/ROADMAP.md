# Lộ trình phát triển X-Advisor

Lộ trình này chuyển [kế hoạch phiên bản 1.0 ngày 01/12/2026](PLAN.vi.md) thành các mốc và 23 nhóm công việc có thể tạo issue. Bản khởi tạo hiện là nền tảng tham chiếu offline; có mã cho một hợp đồng hoặc kịch bản không có nghĩa cả nhóm P0 tương ứng đã hoàn tất. Ví dụ P0 02–03 mới có hợp đồng `Store` và schema/migration SQLite ở mức fixture offline (đã thử đua và crash trên một máy); chưa có phân quyền, secret reference, retention, backup đã diễn tập hay adapter PostgreSQL. Trạng thái triển khai và lệnh chạy theo [README](../README.md).

## Phạm vi và giả định

MVP phục vụ một đơn vị kinh doanh, một kênh chính thức, hội thoại văn bản, kho sản phẩm/FAQ được duyệt và 2–3 deployment AI đã kiểm thử. Có duyệt nháp, takeover, truy vết và phục hồi. Các hành động tài chính, tự gửi mọi tình huống và hỗ trợ mọi model ngay ngày đầu nằm ngoài cam kết MVP.

Ước lượng MVP 4–6 tuần, khoảng 20–30 ngày công kỹ thuật, với một lập trình viên full stack toàn thời gian và chủ nghiệp vụ khoảng 4 giờ/tuần. V1 8–12 tuần là mốc lũy kế nếu bổ sung lập trình viên thứ hai và QA bán thời gian. Chờ xác thực OA, cấp quyền hoặc làm sạch dữ liệu lớn nằm ngoài ước lượng này. Cập nhật lịch sau spike connector và baseline model.

## Các mốc phát triển

| Tuần | Trọng tâm và đầu ra | Điều kiện hoàn thành |
| --- | --- | --- |
| 1 | Khảo sát 10–20 hội thoại điển hình; chốt nghiệp vụ, contract, schema và nguồn dữ liệu; tạo replay harness. | Có ma trận phạm vi, người duyệt dữ liệu, bộ seed eval và demo không gửi. |
| 2 | Connector chính thức đầu tiên; inbox, queue, auth, lịch sử, định danh và UI hội thoại. | Nhận và lưu tin bền vững; replay sự kiện trùng không tạo thêm xử lý nghiệp vụ. |
| 3 | ModelAdapter, một primary và một fallback; dữ liệu sản phẩm, RAG, schema và validator. | Đổi deployment không sửa workflow; trả lời có căn cứ hoặc hỏi lại đúng. |
| 4 | Approval, outbox, handoff, kiểm tra trước gửi, telemetry; pilot có người duyệt. | Gửi đúng nội dung đã duyệt và ID người nhận; tin mới và takeover chặn bản cũ. |
| 5–6 | Sửa theo pilot; chạy eval độc lập; adapter local hoặc CLI phù hợp; backup và runbook MVP. | MVP qua tiêu chí bắt buộc; tiếp tục duyệt nháp nếu chưa đủ dữ liệu tự gửi. |
| 7–8 | Connector thứ hai nếu cần; kiểm thử tải, privacy, quyền dữ liệu, token rotation và vận hành. | Có phục hồi đã diễn tập; không trộn danh tính hoặc chính sách giữa Bot và OA. |
| 9–10 | Canary tự gửi cho FAQ; đánh giá model trên tiếng Việt; giới hạn ngân sách và rollback. | Tổ hợp được chứng nhận mới có traffic tự động; theo dõi và dừng khi có lỗi nghiêm trọng. |
| 11–12 | Hoàn thiện v1, báo cáo hiệu quả; tích hợp một hệ nội bộ theo nhu cầu; tài liệu bàn giao. | Release có danh sách tương thích, lịch trực vận hành và nghiệm thu thực tế. |

## Thứ tự phụ thuộc

Contract và tenant scope đi trước connector. Inbox và định danh đi trước sender. Dữ liệu được duyệt đi trước đánh giá model. Approval, outbox và kiểm tra version đi trước pilot gửi thật. Bộ eval độc lập và kết quả pilot đi trước canary.

Có thể làm song song UI với backend contract, nhập tri thức với connector, và adapter AI với replay harness. Token rotation của OA phải thuộc mốc connector đầu tiên nếu pilot dùng OA; không đợi tới giai đoạn hoàn thiện vận hành.

## 23 nhóm công việc

**P0** là điều kiện mở pilot có gửi qua kênh chính thức. **P1** hoàn thiện v1 và tự gửi giới hạn. **P2** mở rộng sau khi chứng minh hiệu quả. Bảng giữ mã và tiêu chí của kế hoạch gốc; chưa đánh dấu hoàn thành cho các tích hợp chưa được kiểm chứng.

| Mã | Đầu việc | Phụ thuộc và tiêu chí |
| --- | --- | --- |
| P0 01 | Chốt phạm vi, nguồn dữ liệu, ma trận rủi ro. | Chủ nghiệp vụ duyệt danh sách câu được trả lời và phải chuyển người. |
| P0 02 | Định nghĩa ChannelPort, ModelAdapter và ReplyProposal. | Có schema version và test contract mẫu. |
| P0 03 | Migrations, quyền, secret reference và retention tối thiểu. | Không đọc chéo tenant; có thời hạn lưu, đầu mối xóa và dừng sử dụng dữ liệu thu hồi. |
| P0 04 | Connector đầu tiên, xác thực webhook và vòng đời token. | Dựa P0 02–03; nhận sự kiện hợp lệ; OA phải có refresh nguyên tử trước pilot. |
| P0 05 | Inbox, dedupe, DB queue và lease. | Dựa P0 04; crash và replay không làm mất job đã ACK. |
| P0 06 | Conversation version và human ownership. | Tin mới hoặc takeover vô hiệu quyết định cũ. |
| P0 07 | Primary, fallback và parser CLI nếu dùng. | Contract test qua lỗi quota, timeout, từ chối, output thiếu và hủy. |
| P0 08 | Nhập sản phẩm và tri thức đã duyệt. | Giá có revision; retrieval kiểm quyền và không dùng bản hết hạn. |
| P0 09 | Workflow, validator và nhóm bắt buộc handoff. | Không có nguồn thì hỏi hoặc chuyển người; không tự suy diễn giá. |
| P0 10 | UI duyệt và approval gắn snapshot. | Sửa nội dung sinh version mới; người duyệt thấy đúng khách và căn cứ. |
| P0 11 | Outbox, sender, trạng thái chưa xác định và kill switch. | Thử crash trước và sau send; không retry mù khi chưa biết kết quả. |
| P0 12 | Trace, budget, cảnh báo auth, backup và runbook. | Truy vết được; restore tắt sender đến khi đối soát xong lịch sử gửi. |
| P0 13 | Tập eval và pilot có người duyệt. | Có holdout và báo cáo theo model, ý định, lỗi và chi phí. |
| P1 01 | Connector thứ hai nếu cần. | Kiểm khả năng và chính sách riêng; liên kết khách có xác minh. |
| P1 02 | Local inference và phạm vi dữ liệu nội bộ. | Kiểm toàn chuỗi embeddings, OCR, log, egress; không fallback cloud trái phép. |
| P1 03 | Hoàn thiện health, alert và token cho connector bổ sung. | P0 đã có vòng đời token của kênh pilot; mở rộng khi thêm kênh. |
| P1 04 | Tự động hóa retention và quy trình xóa lan truyền. | P0 đã có quy trình tối thiểu; hoàn thiện UI và tự động xóa đúng phạm vi. |
| P1 05 | Load test, fault injection và restore. | Có workload, p95, queue lag, kết quả thử lỗi và giới hạn công suất. |
| P1 06 | Canary và release matrix. | Chỉ cấu hình đã chứng nhận được tự gửi; rollback được diễn tập. |
| P1 07 | Đóng gói và bàn giao v1. | Có hướng dẫn vận hành, bảng tương thích và trách nhiệm cập nhật dữ liệu. |
| P2 01 | Ảnh, giọng nói và chuyên gia theo ngành. | Thêm modality adapters và eval riêng trước bật. |
| P2 02 | CRM, social manager và X-Working. | Connector có ACL, data contract và giới hạn hành động. |
| P2 03 | Tối ưu gateway, nhiều worker hoặc GPU. | Chỉ làm khi số liệu tải và chi phí cho thấy lợi ích. |

## Trạng thái MVP offline (đối chiếu ngày 02/12/2026)

Bảng 23 nhóm ở trên giữ tiêu chí gốc. Cột dưới đây ghi điều **đã chứng minh bằng test trên dữ liệu giả** (mức 1: fixture). Không mục nào đã được thử với Zalo thật, mô hình thật, khách thật hay người duyệt thật; đó là việc của người (H-001 đến H-004 trong `docs/autopilot/PLAN-mvp-2026-12-02.md`).

| Mã | Mức fixture | Còn thiếu để đạt tiêu chí gốc |
| --- | --- | --- |
| P0 01 | Chưa. | Chủ nghiệp vụ duyệt danh sách câu trả lời được và phải chuyển người. Validator chỉ cưỡng chế bốn chủ đề cứng. |
| P0 02 | Đạt: hợp đồng có schema version và test contract. | Chưa có adapter thật. |
| P0 03 | Một phần: migration, tách tenant, secret chỉ ở dạng tham chiếu. | Retention, đầu mối xóa và mã hóa lưu trữ chưa làm. |
| P0 04 | Một phần: receiver xác thực, ACK nhanh, chỉ loopback; kênh giả. | Connector Zalo thật và refresh token nguyên tử. |
| P0 05 | Đạt trên một máy: inbox, dedupe, queue, lease có fencing, dead-letter. | Nhiều máy, lịch retry tự động. |
| P0 06 | Đạt: version hội thoại, người giữ quyền, tin mới vô hiệu nháp cũ. | |
| P0 07 | Một phần: router, ngân sách, từ chối là cuối cùng; mô hình giả. | Adapter API/CLI thật và parser CLI. |
| P0 08 | Đạt: revision, hiệu lực [từ, đến), tenant, giá số nguyên. | Nhập dữ liệu thật đã duyệt. |
| P0 09 | Đạt ở mức quy tắc: chủ đề cứng (hoàn tiền, khiếu nại, pháp lý, thanh toán) thì chuyển người, kể cả khi khách tách ý ra hai tin; giá trong câu trả lời phải khớp sản phẩm trích dẫn, giá không kiểm được chính xác thì chuyển người. Không có nguồn thì chỉ tạo nháp hỏi lại và vẫn cần người duyệt, chưa chuyển người. | Chất lượng trả lời với dữ liệu thật. |
| P0 10 | Đạt trên giao diện cục bộ: duyệt gắn nội dung chính xác, sửa sinh revision mới. | Xác thực người duyệt thật, kiểm thử người dùng. |
| P0 11 | Đạt: outbox không trùng, kill switch, `delivery_unknown` không gửi lại. | Thử crash trên kênh thật. |
| P0 12 | Đạt ở mức công cụ: nhật ký không bí mật, truy vết, ngân sách, backup và restore giữ sender tắt. | Diễn tập định kỳ, cảnh báo ra ngoài. |
| P0 13 | Một phần: bộ chạy eval có dev và holdout, báo cáo theo model, ý định, lỗi, chi phí. | Bộ tình huống thật và pilot có người duyệt. |

Không được gọi bản này là MVP production hay pilot: mới là lõi offline chạy được từ đầu đến cuối bằng `python3 -m x_advisor demo --pipeline`. Lỗi chặn AUD-CODE-026 (giá trong nháp cũ khi duyệt và gửi) đã sửa bằng `SourceGuard`: duyệt và gửi kiểm lại hiệu lực nguồn đã trích, mức fixture trên kho tri thức trong bộ nhớ. Kho tri thức bền vẫn chưa có.

## Điều kiện đóng issue

Mỗi issue cần người phụ trách, phạm vi, phụ thuộc, tiêu chí chấp nhận và bằng chứng kiểm thử. Phân biệt ba mức bằng chứng: chạy fixture offline, chạy adapter trên tài khoản thử, và nghiệm thu pilot. Không dùng mức thứ nhất để ghi hoàn tất mức thứ hai hoặc thứ ba.

Với issue liên quan model, ghi deployment/model ID, adapter version, prompt version, knowledge revision và tập eval. Với issue gửi tin, ghi tài khoản kênh, kiểu credential, kết quả test takeover, timeout và đối soát. Không đưa dữ liệu khách hoặc secret vào issue/PR.

## Các cổng mở tự động hóa

1. Qua contract test và bộ eval offline cho đúng deployment, prompt và nhóm nghiệp vụ.
2. Chạy quan sát và duyệt nháp; thu thập đủ ca thực tế, bao gồm tình huống khó và giờ cao điểm.
3. Chỉ chọn FAQ rủi ro thấp, nguồn ổn định, không chứa giao dịch hoặc thông tin khách nhạy cảm.
4. Mở canary khoảng 5% lưu lượng đủ điều kiện với trần số tin và thời gian theo dõi do chủ nghiệp vụ đặt.
5. Tăng 20%, 50%, rồi 100% trong chính nhóm đã chứng nhận nếu đạt; không tự mở sang nghiệp vụ khác.
6. Dừng nhóm liên quan khi có một lỗi nghiêm trọng đã xác minh và quay về duyệt nháp.

Tập eval khởi đầu dự kiến 300–500 ca tiếng Việt, tách bộ phát triển và holdout theo hội thoại hoặc nguồn. Mục tiêu FAQ ít nhất 95% ca holdout đạt rubric chỉ là cổng xem xét pilot. Giá và dữ kiện bắt buộc phải khớp nguồn hoặc từ chối trả lời đúng trong toàn bộ ca kiểm thử đã định nghĩa; không suy ra sai số thực tế bằng 0.

## Trách nhiệm

Chủ nghiệp vụ duyệt dữ liệu, chính sách và phạm vi tự động hóa. Lập trình viên chính chịu trách nhiệm dữ liệu, workflow, sender và phục hồi. Lập trình viên bổ sung nhận dashboard hoặc adapter theo contract. QA giữ bộ nghiệm thu, thử lỗi và cách ly khách hàng. AI hỗ trợ phát triển không thay người chịu trách nhiệm kiểm chứng.

Hướng dẫn kết nối nằm trong [INTEGRATIONS.md](INTEGRATIONS.md); các bước khi sự cố nằm trong [OPERATIONS.md](OPERATIONS.md).
