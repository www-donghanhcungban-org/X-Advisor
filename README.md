# X-Advisor

Nền tảng tư vấn Zalo độc lập với nhà cung cấp AI: tách kết nối kênh, kết nối mô hình, tri thức và quyền gửi.

**Trạng thái: kế hoạch phát triển và lõi tham chiếu chạy offline.** Repository này chưa phải bot Zalo vận hành thực tế. Demo dùng dữ liệu giả, provider giả lập và sender trong bộ nhớ; không gọi API AI, không chạy CLI AI và không gửi tin ra ngoài.

## Bắt đầu

Yêu cầu Python 3.11+. Từ thư mục repository, không cần cài dependency để chạy:

```bash
PYTHONPATH=src python3 -m x_advisor demo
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

## Đã có trong PR nền tảng

| Thành phần | Hiện trạng |
|---|---|
| Kế hoạch chi tiết | Toàn văn kế hoạch, 31 nguồn chính thức và bản Word |
| Kiến trúc và backlog | Ranh giới thành phần, lộ trình MVP 4–6 tuần và v1 8–12 tuần theo giả định nhân lực |
| Danh mục deployment | Lọc theo tenant, loại dữ liệu, khả năng, quyền sử dụng và vị trí thực thi |
| Provider contract | Giao diện chung và provider DEMO xác định, không kết nối ngoài |
| Lõi hội thoại | ID ổn định, nhận diện sự kiện trùng, phiên bản hội thoại và bản nháp; văn bản tiếng Việt được chuẩn hóa NFC ở biên (NFD và NFC là cùng một chuỗi) |
| Lưu trữ | `Store` tách khỏi luật workflow; `InMemoryStore` và `SqliteStore` (thư viện chuẩn, schema có phiên bản, migration lên/xuống, giao dịch `BEGIN IMMEDIATE`) chạy chung một bộ contract test |
| Duyệt và gửi | Ràng buộc nội dung/người nhận, tiếp quản, nút dừng, kết quả gửi chưa rõ |
| Kiểm thử | Các tình huống nghiệp vụ và lỗi có thể làm gửi nhầm hoặc vượt ràng buộc |
| CI | Kiểm thử, demo và kiểm tra cài package trên Python 3.11 và 3.13 |

Các mục trên là nền tảng để phát triển. Model thật, API server, webhook, giao diện nhân viên và sender Zalo thuộc các PR tiếp theo (kho lưu trữ `SqliteStore` đã có, xem mục dưới).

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

- **Cấu hình:** lõi không đọc biến môi trường và không có bí mật cần đặt, nên không có `.env.example`. Lệnh `x-advisor demo` nhận `--config <tệp JSON deployment>` và `--db <tệp SQLite>`; `x-advisor --version` in phiên bản. Không có tùy chọn nào nhận mật khẩu hay token trên dòng lệnh.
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
| `src/x_advisor/__main__.py` | Demo offline và CLI |
| `config/deployments.example.json` | Cấu hình mẫu; kết nối thật bị tắt |
| `tests/` | Kiểm thử ràng buộc nghiệp vụ |

## Giới hạn hiện tại

- `InMemoryAdvisor` chỉ nằm trong bộ nhớ, một tiến trình, mất dữ liệu khi dừng; không dùng như hàng đợi hay outbox production.
- `SqliteStore` bền vững và an toàn khi nhiều kết nối trên một máy dùng chung một tệp (đã thử đua `send`, `receive`, crash sau khi ghi `sending`). Đây vẫn **chưa phải outbox production**: chưa có worker/lease, lịch retry, mã hóa lưu trữ, retention, xóa lan truyền, backup/restore đã diễn tập, hay hỗ trợ nhiều máy. Cần SQLite 3.37 trở lên. Cơ sở dữ liệu thật phải được sao lưu trước khi migration; migration xuống bản cũ xóa dữ liệu và chỉ dành cho phát triển.
- Công tắc dừng gửi được lưu bền; cơ sở dữ liệu mới mặc định **dừng gửi**, và sau khi restore phải bật lại có chủ đích sau khi đối soát lịch sử gửi. Draft ở trạng thái `sending` sau crash giữ hội thoại cho tới khi đối soát bằng `resolve_delivery`.
- Chỉ dùng demo trong một tiến trình. Chưa có webhook xác thực, xác thực nhân viên, token rotation hoặc kiểm tra cửa sổ gửi của Zalo.
- MockProvider không phải AI và không chứng minh chất lượng tiếng Việt hoặc tính đúng của câu trả lời thực tế.
- Trạng thái `delivery_unknown` giữ hội thoại để tránh gửi lại mù. `resolve_delivery` chỉ ghi kết quả đối soát do người phụ trách xác nhận kèm bằng chứng; việc truy vấn kênh thật và xác thực người đối soát chưa được triển khai (kết quả đối soát được lưu ở `SqliteStore`, nhưng `operator_id` vẫn là chuỗi do bên gọi cung cấp). Nếu nhà cung cấp nhận tin sau khi người vận hành đã chốt `NOT_SENT`, nháp quay lại `delivery_unknown` kèm `provider_message_id` và hội thoại tiếp tục bị giữ.
- Draft ghi `provenance` (tenant, deployment, model, phiên bản prompt, revision tri thức) để truy vết; trường này không cấp quyền gửi và hiện do bên gọi cung cấp.
- CI và kiểm thử local không thay thế pilot có người duyệt. Tự gửi chỉ mở sau khi hoàn thành các điều kiện trong kế hoạch.

## Bước phát triển tiếp theo

1. Chốt kênh Zalo chính thức, phạm vi dữ liệu và chủ nghiệp vụ.
2. Xác thực webhook, job theo hội thoại có lease/retry, mã hóa, retention và backup (lớp lưu bền `SqliteStore` đã có ở mức tham chiếu; dữ liệu kinh doanh, người dùng và quyền vẫn chưa có).
3. Tích hợp một provider thật sau khi xác minh phương thức truy cập được phép.
4. Bổ sung màn hình duyệt, sender có đối soát và kiểm thử các lỗi kênh.
5. Pilot duyệt nháp rồi mở từng nhóm FAQ đã đạt tiêu chí.

Thông tin nền tảng trong tài liệu được đối chiếu ngày **01/12/2026**. Chỉ tiêu và dự toán là đề xuất kế hoạch, chưa phải benchmark hệ thống thực tế.
