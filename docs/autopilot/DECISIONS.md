# Nhật ký quyết định tự duyệt

> Ghi bởi `xt.py loop decide`. Phiên chính tự duyệt điểm quyết định theo tiêu chí chất lượng cuối (`LOOP-STOP-018`, ADR-0008 của khung). Người xem lại bất cứ lúc nào; đổi ý → quyết định mới ghi "thay D-NNN", không sửa mục cũ. Chủ dự án quyết đề xuất "Khi chạy thật" bằng `xt.py loop decide-prod` (mục mới), không đổi nhãn dòng cũ.

### D-001 · 2026-12-01T07:32:40+00:00 · Duyệt PLAN lưu trữ SQLite cho lõi X-Advisor (T-001..T-006)

- Phương án: (1) SQLite thư viện chuẩn sau Store protocol, contract test trên cả hai store · (2) Chọn ngay Postgres + ORM
- Chọn: SQLite thư viện chuẩn sau Store protocol, contract test trên cả hai store
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: giữ lõi không phụ thuộc, giao dịch BEGIN IMMEDIATE đủ cho một máy; test được; đường lùi là InMemoryStore; không cần tài khoản hay dịch vụ ngoài
- Đường lùi: Bỏ SqliteStore, giữ Store protocol; thêm adapter Postgres sau cùng contract test
