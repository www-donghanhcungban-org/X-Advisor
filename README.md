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
```

## Đã có trong PR nền tảng

| Thành phần | Hiện trạng |
|---|---|
| Kế hoạch chi tiết | Toàn văn kế hoạch, 31 nguồn chính thức và bản Word |
| Kiến trúc và backlog | Ranh giới thành phần, lộ trình MVP 4–6 tuần và v1 8–12 tuần theo giả định nhân lực |
| Danh mục deployment | Lọc theo tenant, loại dữ liệu, khả năng, quyền sử dụng và vị trí thực thi |
| Provider contract | Giao diện chung và provider DEMO xác định, không kết nối ngoài |
| Lõi hội thoại | ID ổn định, nhận diện sự kiện trùng, phiên bản hội thoại và bản nháp |
| Duyệt và gửi | Ràng buộc nội dung/người nhận, tiếp quản, nút dừng, kết quả gửi chưa rõ |
| Kiểm thử | Các tình huống nghiệp vụ và lỗi có thể làm gửi nhầm hoặc vượt ràng buộc |
| CI | Kiểm thử, demo và kiểm tra cài package trên Python 3.11 và 3.13 |

Các mục trên là nền tảng để phát triển. Model thật, API server, database, webhook, giao diện nhân viên và sender Zalo thuộc các PR tiếp theo.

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
| `src/x_advisor/workflow.py` | Luồng tham chiếu trong bộ nhớ |
| `src/x_advisor/models.py` | Yêu cầu và danh mục deployment |
| `src/x_advisor/providers.py` | Hợp đồng provider và provider giả lập |
| `src/x_advisor/__main__.py` | Demo offline và CLI |
| `config/deployments.example.json` | Cấu hình mẫu; kết nối thật bị tắt |
| `tests/` | Kiểm thử ràng buộc nghiệp vụ |

## Giới hạn hiện tại

- Dữ liệu chỉ nằm trong bộ nhớ và mất khi tiến trình dừng. Chưa có giao dịch database, khóa liên tiến trình hoặc outbox bền vững.
- Chỉ dùng demo trong một tiến trình. Chưa có webhook xác thực, xác thực nhân viên, token rotation hoặc kiểm tra cửa sổ gửi của Zalo.
- MockProvider không phải AI và không chứng minh chất lượng tiếng Việt hoặc tính đúng của câu trả lời thực tế.
- Trạng thái `delivery_unknown` giữ hội thoại để tránh gửi lại mù. `resolve_delivery` chỉ ghi kết quả đối soát do người phụ trách xác nhận kèm bằng chứng; việc truy vấn kênh thật, xác thực người đối soát và lưu bền vững chưa được triển khai.
- Draft ghi `provenance` (tenant, deployment, model, phiên bản prompt, revision tri thức) để truy vết; trường này không cấp quyền gửi và hiện do bên gọi cung cấp.
- CI và kiểm thử local không thay thế pilot có người duyệt. Tự gửi chỉ mở sau khi hoàn thành các điều kiện trong kế hoạch.

## Bước phát triển tiếp theo

1. Chốt kênh Zalo chính thức, phạm vi dữ liệu và chủ nghiệp vụ.
2. Xây lớp lưu bền vững, xác thực webhook và job theo hội thoại.
3. Tích hợp một provider thật sau khi xác minh phương thức truy cập được phép.
4. Bổ sung màn hình duyệt, sender có đối soát và kiểm thử các lỗi kênh.
5. Pilot duyệt nháp rồi mở từng nhóm FAQ đã đạt tiêu chí.

Thông tin nền tảng trong tài liệu được đối chiếu ngày **01/12/2026**. Chỉ tiêu và dự toán là đề xuất kế hoạch, chưa phải benchmark hệ thống thực tế.
