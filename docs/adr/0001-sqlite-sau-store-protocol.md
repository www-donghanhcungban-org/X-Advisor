---
status: accepted
implementation-status: done (PR #3 và nhánh feat/sqlite-persistence)
date: 2026-12-01
decision-makers: phiên chính (tự duyệt, D-001 trong docs/autopilot/DECISIONS.md)
consulted: reviewer độc lập (reviewer-alt), kết quả rà ngày 2026-12-01
informed: chủ dự án
---

# ADR-0001: Lưu trạng thái workflow bằng SQLite sau một `Store` protocol

## Bối cảnh và vấn đề (Context and Problem Statement)
Lõi duyệt và gửi chỉ nằm trong bộ nhớ nên mất dữ liệu khi dừng và không an toàn khi nhiều tiến trình cùng chạy. Connector, worker và pilot đều cần trạng thái bền vững mà vẫn giữ các bất biến: duyệt gắn chính xác nội dung, takeover vô hiệu hóa nháp cũ, nút dừng gửi mặc định bật, và `sending`/`delivery_unknown` giữ hội thoại.

## Yếu tố quyết định (Decision Drivers)
- Không thêm phụ thuộc runtime và không cần tài khoản hay dịch vụ ngoài.
- Giao dịch thật (tất cả hoặc không) và an toàn khi nhiều kết nối dùng chung một tệp.
- Luật nghiệp vụ không được gắn với một cơ sở dữ liệu cụ thể; có đường lùi và đường tiến sang PostgreSQL.
- Kiểm thử được: cùng một bộ test chạy trên mọi nơi lưu.

## Các phương án đã cân nhắc (Considered Options)
1. SQLite (thư viện chuẩn) sau `Store` protocol, kèm contract test chạy trên cả `InMemoryStore` và `SqliteStore`.
2. Chọn ngay PostgreSQL cùng một ORM.
3. Giữ lõi trong bộ nhớ.

## Quyết định (Decision Outcome)
Chọn **phương án 1**, vì không cần phụ thuộc hay dịch vụ ngoài, có giao dịch `BEGIN IMMEDIATE`, và `Store` protocol cho phép thêm adapter PostgreSQL sau mà không đổi luật workflow.

Phiên bản/nguồn đã xác minh: SQLite 3.46.1 trên máy phát triển; yêu cầu tối thiểu 3.37 vì dùng bảng `STRICT` (SQLite STRICT tables: https://www.sqlite.org/stricttables.html, kiểm lại ngày 2026-12-01: bảng `STRICT` có từ SQLite 3.37.0, phát hành 2021-11-27).

### Hệ quả (Consequences)
- Tốt: trạng thái bền vững; đã thử đua `send`/`receive` giữa nhiều kết nối và crash sau khi ghi `sending`; schema có phiên bản và migration lên/xuống.
- Xấu / đánh đổi chấp nhận: SQLite chỉ phục vụ một máy; không có worker lease, lịch retry, mã hóa lưu trữ, retention hay backup đã diễn tập. Không được gọi nó là outbox production (AGENTS.md).
- Việc phải làm tiếp: adapter PostgreSQL chạy đúng bộ contract test (tests/test_store_contract.py); P0 03 phần quyền, secret reference và retention.

### Xác nhận (Confirmation)
`PYTHONPATH=src python3 -m unittest discover -s tests -p test_store_contract.py` và `tests.test_sqlite_concurrency`; mọi store mới phải qua cùng các bộ test đó.

## Ưu / nhược từng phương án (Pros and Cons of the Options)
### SQLite sau `Store` protocol
- Tốt: không phụ thuộc, giao dịch thật, kiểm thử offline.
- Trung lập: một máy, WAL cần hệ thống tệp cục bộ.
- Xấu: không thay thế kiến trúc đích (PostgreSQL, worker, lease).

### PostgreSQL và ORM ngay
- Tốt: khớp kiến trúc đích, nhiều máy.
- Xấu: thêm phụ thuộc, dịch vụ và cấu hình trước khi có nhu cầu đã chứng minh.

### Giữ trong bộ nhớ
- Tốt: đơn giản.
- Xấu: mất dữ liệu, không an toàn khi nhiều tiến trình.
