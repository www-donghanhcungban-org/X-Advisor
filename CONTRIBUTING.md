# Phát triển X-Advisor

## Chuẩn bị

Dùng Python 3.11 trở lên. Demo và kiểm thử không yêu cầu thư viện runtime bên ngoài, tài khoản AI hoặc tài khoản Zalo.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m x_advisor demo
```

Có thể cài package trong môi trường ảo bằng `python3 -m pip install -e .` để dùng lệnh `x-advisor demo`.

## Một thay đổi nên có

1. Mô tả vấn đề và hành vi mong muốn.
2. Phạm vi nhỏ, nối với một mục trong [backlog](docs/ROADMAP.md).
3. Kiểm thử có thể phát hiện lỗi nghiệp vụ hoặc lỗi ranh giới quyền liên quan.
4. Cập nhật tài liệu khi hợp đồng hoặc trạng thái triển khai thay đổi.

## Thêm nhà cung cấp hoặc kênh thật

Thực hiện thành PR riêng sau khi chốt phương thức truy cập và quyền sử dụng. Đọc [hướng dẫn tích hợp](docs/INTEGRATIONS.md). Đầu ra của adapter không tự cấp quyền gửi. Mọi fallback phải giữ ràng buộc dữ liệu và khả năng bắt buộc của yêu cầu.

Không dùng dữ liệu khách thật trong fixture; không đưa credential vào repository. Phần lưu bền vững, webhook, chữ ký, hạn mức và nhận diện kết quả gửi chưa rõ phải được hoàn thiện trước pilot có khách thật.

