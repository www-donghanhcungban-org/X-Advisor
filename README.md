# X-Advisor

Nền tảng tư vấn Zalo độc lập với nhà cung cấp AI: tách kết nối kênh, kết nối mô hình, tri thức và quyền gửi.

**Trạng thái: lõi tham chiếu chạy offline, đủ các mô đun của MVP ở mức fixture; chưa phải bot Zalo vận hành thực tế.** Repository có luồng đầy đủ từ sự kiện kênh đến nháp có nguồn, duyệt của người, outbox và gửi qua kênh giả, nhưng mọi thứ chạy trên dữ liệu giả, kênh giả và adapter tất định (không phải AI). Không gọi API AI, không chạy CLI AI, không có tài khoản kênh thật và không gửi tin ra ngoài. Xem mục "Mức bằng chứng của MVP" để biết cái gì đã được chứng minh và cái gì chưa.

## Bắt đầu

Yêu cầu Python 3.11+. Từ thư mục repository, không cần cài dependency để chạy:

```bash
PYTHONPATH=src python3 -m x_advisor demo
PYTHONPATH=src python3 -m x_advisor demo --pipeline   # toàn luồng: sự kiện, nháp có nguồn, duyệt, gửi giả lập, chuyển người
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Demo đi qua các bước: nhận sự kiện → chọn deployment phù hợp → tạo nội dung mẫu có nhãn DEMO → tạo nháp → duyệt → bật sender giả lập → kiểm tra lần cuối → ghi nhận gửi trong bộ nhớ.

Nếu muốn dùng lệnh `x-advisor`:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e .
x-advisor demo
x-advisor demo --db /tmp/x-advisor-demo.sqlite3   # cùng luồng, lưu bền trên SQLite (chỉ dữ liệu demo)
```

## Đã có

| Thành phần | Hiện trạng |
|---|---|
| Kế hoạch chi tiết | Toàn văn kế hoạch, 31 nguồn chính thức và bản Word |
| Kiến trúc và backlog | Ranh giới thành phần, lộ trình MVP 4–6 tuần và v1 8–12 tuần theo giả định nhân lực |
| Danh mục deployment | Lọc theo tenant, loại dữ liệu, khả năng, quyền sử dụng và vị trí thực thi |
| Hợp đồng | `ChannelPort`, `ModelAdapter`, `ReplyProposal` có `schema_version`; quyết định quyền do mã tính, không đọc từ model |
| Lõi hội thoại | ID ổn định, nhận diện sự kiện trùng, phiên bản hội thoại và bản nháp; văn bản tiếng Việt được chuẩn hóa NFC ở biên |
| Lưu trữ | `Store` tách khỏi luật workflow; `InMemoryStore` và `SqliteStore` (schema có phiên bản, migration lên/xuống, giao dịch `BEGIN IMMEDIATE`) chạy chung một bộ contract test |
| Hộp thư và hàng đợi | Lưu sự kiện và job trong một giao dịch, chống trùng, job theo hội thoại có lease, fencing và dead-letter |
| Tri thức | Sản phẩm và FAQ đã duyệt có revision bất biến, hiệu lực, phạm vi tenant; giá là số nguyên |
| Kiểm tra nghiệp vụ | Nguồn trích dẫn phải còn hiệu lực, giá phải khớp nguồn, hoàn tiền, khiếu nại, pháp lý, thanh toán chuyển người (danh sách tạm, chưa được chủ nghiệp vụ duyệt) |
| Router mô hình | Chính và dự phòng theo registry, không nới `local_only`, từ chối là kết quả cuối, kiểm ngân sách trước mỗi lần gọi |
| Duyệt và gửi | Ràng buộc nội dung/người nhận, tiếp quản, nút dừng, outbox có lease, không gửi lại khi chưa rõ kết quả, sau restore sender tắt đến khi đối soát |
| Webhook và giao diện duyệt | Máy chủ chỉ nghe loopback: nhận sự kiện (ghi rồi ACK, không chờ model) và giao diện duyệt (token tới người vận hành có phạm vi tenant, duyệt đúng nội dung đã thấy) |
| Vận hành | Nhật ký không chứa bí mật, truy vết một lần gửi, ngân sách theo tenant, cảnh báo xác thực, sao lưu và khôi phục |
| Đánh giá | Bộ chạy eval offline, chia dev và holdout theo hội thoại, báo cáo theo model, ý định, loại lỗi, chi phí |
| Luồng đầy đủ | `Pipeline` nối sự kiện tới nháp có nguồn; `x-advisor demo --pipeline` |
| Kiểm thử | Các tình huống nghiệp vụ và lỗi có thể làm gửi nhầm hoặc vượt ràng buộc |
| CI | Kiểm thử, demo và kiểm tra cài package trên Python 3.11 và 3.13 |

## Mức bằng chứng của MVP

ROADMAP phân biệt ba mức: chạy fixture offline, chạy adapter trên tài khoản thử, nghiệm thu pilot. Repository này mới ở **mức thứ nhất** và không được dùng mức đó để tuyên bố mức cao hơn.

| Việc của MVP | Mức đã đạt | Chưa có (cần tài khoản, khóa hoặc người) |
|---|---|---|
| Kênh (P0 04) | Webhook với kênh giả, xác thực secret token, ACK không chờ model | Connector Zalo thật, token OA và xoay vòng, tài khoản thử |
| Mô hình (P0 07) | Router và adapter tất định; mọi kiểu lỗi chuẩn hóa | Deployment API, CLI hoặc local thật, khóa và quyền sử dụng |
| Tri thức và nghiệp vụ (P0 01, 08, 09) | Kho có revision, validator, chủ đề chuyển người tạm | Chủ nghiệp vụ duyệt phạm vi và danh sách chuyển người, dữ liệu thật |
| Duyệt, outbox, gửi (P0 10, 11) | Giao diện cục bộ, outbox, crash ở từng điểm, đối soát | Đăng nhập người duyệt thật, TLS, sender thật |
| Vận hành (P0 12) | Trace, ngân sách, sao lưu và khôi phục đã diễn tập trên một máy | Giám sát thật, cảnh báo tới người, diễn tập khôi phục ở môi trường vận hành |
| Đánh giá và pilot (P0 13) | Bộ chạy eval và 18 tình huống tổng hợp | Tập 300–500 ca thật, holdout thật, pilot có người duyệt |

Các số đo từ tình huống tổng hợp chỉ cho biết bộ chạy đang hoạt động; chúng không nói gì về chất lượng với khách hàng thật.

## Kiến trúc mục tiêu

```mermaid
flowchart TD
    A["Zalo Bot hoặc OA"] --> B["Xác thực và lưu sự kiện"]
    B --> C["Hàng đợi theo hội thoại"]
    C --> D["Điều phối tư vấn"]
    K["Dữ liệu đã duyệt"] --> D
    D --> M["Adapter AI đủ điều kiện"]
    M --> P["Kiểm tra nghiệp vụ"]
    P -->|"Cần duyệt"| H["Nhân viên"]
    P -->|"Đủ điều kiện"| O["Outbox"]
    H --> O
    O --> S["Kiểm tra lần cuối và gửi"]
```

Model tạo đề xuất; chương trình quyết định quyền hành động. Hợp đồng tích hợp hỗ trợ mở rộng API, CLI và local theo khả năng, điều kiện sử dụng và chất lượng đã kiểm thử. Không mặc định mọi model có tính năng tương đương.

## Cấu hình, đóng góp và báo lỗi

- **Cấu hình:** lõi không đọc biến môi trường và không có bí mật cần đặt, nên không có `.env.example`. Lệnh `x-advisor demo` nhận `--config <tệp JSON deployment>`, `--db <tệp SQLite>` và `--pipeline` (chạy toàn luồng offline: sự kiện kênh giả, nháp có nguồn trích dẫn, duyệt, gửi giả lập, chuyển người, tin mới chặn bản cũ; không dùng chung với hai tùy chọn kia); `x-advisor --version` in phiên bản. Không có tùy chọn nào nhận mật khẩu hay token trên dòng lệnh.
- **Phiên bản và phát hành:** theo Semantic Versioning 2.0.0; các bản `0.y.z` **chưa ổn định**, API có thể đổi giữa hai bản. `release-please` chạy theo yêu cầu, không chạy mỗi lần push (D-012): `gh workflow run release-please.yml` mở PR phát hành từ Conventional Commits để tăng phiên bản và viết `CHANGELOG.md`; PR do `GITHUB_TOKEN` mở nên không có CI, đóng rồi mở lại PR bằng tài khoản người để kích CI; sửa `VERSION` cho khớp `pyproject.toml` trong PR đó (release-please không cập nhật `VERSION`, test `test_version_file_matches_pyproject` đỏ nếu quên) và đưa `## [Unreleased]` lên đầu `CHANGELOG.md` (release-please chèn bản mới phía trên nó, test `changelog_problems` đỏ nếu quên); sau khi merge, chạy lại `gh workflow run release-please.yml` để tạo tag và GitHub release. Chưa publish lên PyPI (D-005) nên chưa có publisher OIDC hay attestation.
- **Yêu cầu và ma trận phiên bản:** Python 3.11+ (CI kiểm 3.11 và 3.13); SQLite 3.37+ cho `SqliteStore`.
- **Đóng góp:** xem [CONTRIBUTING.md](CONTRIBUTING.md) và [CHANGELOG.md](CHANGELOG.md).
- **Báo lỗ hổng:** xem [SECURITY.md](SECURITY.md); không mở issue công khai.
- **Giấy phép:** [MIT](LICENSE).

## Tài liệu

- [Kế hoạch phát triển đầy đủ](docs/PLAN.vi.md): toàn văn 17 mục, bảng dữ liệu, đánh giá, chi phí và nguồn.
- [Bản Word](docs/plan/Ke-hoach-phat-trien-Zalo-da-mo-hinh-AI-2026-12-01.docx).
- [Kiến trúc](docs/ARCHITECTURE.md).
- [Lộ trình và backlog](docs/ROADMAP.md).
- [Hợp đồng tích hợp và điều kiện sử dụng](docs/INTEGRATIONS.md).
- [Vận hành và điều kiện trước pilot](docs/OPERATIONS.md).
- [Hướng dẫn đóng góp](CONTRIBUTING.md).

## Cấu trúc mã

| Đường dẫn | Vai trò |
|---|---|
| `src/x_advisor/domain.py` | Danh tính hội thoại, nháp, duyệt và các trạng thái |
| `src/x_advisor/policy.py` | Điều kiện phải đúng trước khi gửi |
| `src/x_advisor/workflow.py` | Luật duyệt/gửi (`Advisor`) trên một `Store`; `InMemoryAdvisor` giữ bản trong bộ nhớ |
| `src/x_advisor/store.py` | Hợp đồng `Store` và `InMemoryStore` |
| `src/x_advisor/sqlite_store.py` | `SqliteStore`: lưu bền, nhiều kết nối dùng chung một tệp |
| `src/x_advisor/migrations.py` | Schema SQLite có phiên bản, migration lên/xuống |
| `src/x_advisor/models.py` | Yêu cầu và danh mục deployment |
| `src/x_advisor/providers.py` | Hợp đồng provider và provider giả lập |
| `src/x_advisor/contracts.py` | `ChannelPort`, `ModelAdapter`, `ReplyProposal`, quyết định quyền do mã tính |
| `src/x_advisor/jobs.py`, `outbox.py` | Job và entry outbox: trạng thái, lease, kiểu dữ liệu |
| `src/x_advisor/knowledge.py` | Kho sản phẩm và FAQ đã duyệt có revision |
| `src/x_advisor/validator.py` | Kiểm nguồn, giá, chủ đề bắt buộc chuyển người |
| `src/x_advisor/router.py` | Chọn deployment, dự phòng, ngân sách, hủy |
| `src/x_advisor/webhook.py`, `mock_channel.py` | Máy chủ nhận sự kiện (loopback) và kênh giả tham chiếu |
| `src/x_advisor/review_console.py` | Giao diện duyệt cục bộ (loopback, token, phạm vi tenant) |
| `src/x_advisor/ops.py` | Nhật ký, truy vết, ngân sách, cảnh báo, sao lưu và khôi phục |
| `src/x_advisor/eval.py` | Bộ chạy eval offline |
| `src/x_advisor/pipeline.py` | Nối sự kiện thành nháp có nguồn; adapter tất định để chạy offline |
| `src/x_advisor/__main__.py` | Demo offline và CLI |
| `config/deployments.example.json` | Cấu hình mẫu; kết nối thật bị tắt |
| `tests/` | Kiểm thử ràng buộc nghiệp vụ |

## Giới hạn hiện tại

- `InMemoryAdvisor` chỉ nằm trong bộ nhớ, một tiến trình, mất dữ liệu khi dừng; không dùng như hàng đợi hay outbox production.
- `SqliteStore` bền vững và an toàn khi nhiều kết nối trên một máy dùng chung một tệp (đã thử đua `send`, `receive`, lease job và outbox, crash ở từng điểm của việc gửi). Job và outbox có lease, fencing và dead-letter, nhưng đây vẫn **chưa phải outbox production**: chưa có lịch retry tự động, mã hóa lưu trữ, retention, xóa lan truyền, hay hỗ trợ nhiều máy; sao lưu và khôi phục mới được thử trên một máy. Cần SQLite 3.37 trở lên. Cơ sở dữ liệu thật phải được sao lưu trước khi migration; migration xuống bản cũ xóa dữ liệu và chỉ dành cho phát triển.
- Công tắc dừng gửi được lưu bền; cơ sở dữ liệu mới mặc định **dừng gửi**. `restore_database` tự đặt kill switch và cờ chờ đối soát vào tệp khôi phục trước khi tệp đó xuất hiện, nên worker nào mở nó cũng không gửi được cho tới khi người vận hành đối soát (`confirm_reconciled`) rồi tắt kill switch. Draft ở trạng thái `sending` sau crash giữ hội thoại cho tới khi đối soát bằng `resolve_delivery`.
- Webhook và giao diện duyệt chỉ nghe loopback, xử lý một yêu cầu một lúc; hạn đọc tính cho từng lần đọc nên client nhỏ giọt từng byte vẫn giữ được máy chủ (đặt sau proxy đệm yêu cầu). Chưa có TLS, đăng nhập người vận hành thật (token cấu hình sẵn), xoay vòng token hay kiểm tra cửa sổ gửi của Zalo.
- MockProvider không phải AI và không chứng minh chất lượng tiếng Việt hoặc tính đúng của câu trả lời thực tế.
- Hiệu lực tri thức chỉ được kiểm khi tạo nháp, chưa được kiểm lại khi duyệt hoặc gửi. Đã tái hiện nháp giá cũ vẫn được sender giả gửi sau khi có revision giá mới (AUD-CODE-026); đây là lỗi chặn phát hành và cần sửa trước khi kết nối kênh thật.
- Trạng thái `delivery_unknown` giữ hội thoại để tránh gửi lại mù. `resolve_delivery` chỉ ghi kết quả đối soát do người phụ trách xác nhận kèm bằng chứng; việc truy vấn kênh thật và xác thực người đối soát chưa được triển khai (kết quả đối soát được lưu ở `SqliteStore`, nhưng `operator_id` vẫn là chuỗi do bên gọi cung cấp). Nếu nhà cung cấp nhận tin sau khi người vận hành đã chốt `NOT_SENT`, nháp quay lại `delivery_unknown` kèm `provider_message_id` và hội thoại tiếp tục bị giữ.
- Draft ghi `provenance` (tenant, deployment, model, phiên bản prompt, revision tri thức) để truy vết; trường này không cấp quyền gửi và hiện do bên gọi cung cấp.
- CI và kiểm thử local không thay thế pilot có người duyệt. Tự gửi chỉ mở sau khi hoàn thành các điều kiện trong kế hoạch.

## Bước phát triển tiếp theo

1. Chốt kênh Zalo chính thức, phạm vi dữ liệu và chủ nghiệp vụ (danh sách câu được trả lời và nhóm chuyển người).
2. Viết connector thật cho kênh đó (xác thực theo tài liệu của kênh, vòng đời token) và kiểm trên tài khoản thử được cho phép.
3. Tích hợp một deployment mô hình thật sau khi xác minh phương thức truy cập được phép; lập tập eval 300–500 ca thật.
4. Chuyển kho lưu trữ sang PostgreSQL (hàng đợi, nhiều máy), thêm mã hóa lưu trữ, retention và diễn tập khôi phục ở môi trường vận hành.
5. Đăng nhập người vận hành thật và TLS cho giao diện duyệt; giám sát và cảnh báo tới người.
6. Pilot duyệt nháp rồi mở từng nhóm FAQ đã đạt tiêu chí.

Thông tin nền tảng trong tài liệu được đối chiếu ngày **01/12/2026**. Chỉ tiêu và dự toán là đề xuất kế hoạch, chưa phải benchmark hệ thống thực tế.
