# Nhật ký quyết định tự duyệt

> Ghi bởi `xt.py loop decide`. Phiên chính tự duyệt điểm quyết định theo tiêu chí chất lượng cuối (`LOOP-STOP-018`, ADR-0008 của khung). Người xem lại bất cứ lúc nào; đổi ý → quyết định mới ghi "thay D-NNN", không sửa mục cũ. Chủ dự án quyết đề xuất "Khi chạy thật" bằng `xt.py loop decide-prod` (mục mới), không đổi nhãn dòng cũ.

### D-001 · 2026-12-01T07:32:40+00:00 · Duyệt PLAN lưu trữ SQLite cho lõi X-Advisor (T-001..T-006)

- Phương án: (1) SQLite thư viện chuẩn sau Store protocol, contract test trên cả hai store · (2) Chọn ngay Postgres + ORM
- Chọn: SQLite thư viện chuẩn sau Store protocol, contract test trên cả hai store
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: giữ lõi không phụ thuộc, giao dịch BEGIN IMMEDIATE đủ cho một máy; test được; đường lùi là InMemoryStore; không cần tài khoản hay dịch vụ ngoài
- Đường lùi: Bỏ SqliteStore, giữ Store protocol; thêm adapter Postgres sau cùng contract test

### D-002 · 2026-12-01T07:40:47+00:00 · 72 mục MUST của BLUEPRINT còn mở sau khi xong T-001..T-006: làm tiếp trong đợt này?

- Phương án: (1) Dừng đợt tại phạm vi PLAN đã duyệt; MUST blueprint thuộc /complete do người đề xuất · (2) Tự mở rộng sang toàn bộ 72 MUST (cấu hình, dữ liệu, bảo mật cơ bản...)
- Chọn: Dừng đợt tại phạm vi PLAN đã duyệt; MUST blueprint thuộc /complete do người đề xuất
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: phạm vi người đã xác nhận là lưu trữ SQLite; 72 mục MUST là checklist rộng (delivery_phase harden thuộc /complete, ADR-0046), tick hàng loạt dễ thành khai báo suông; giữ PR nhỏ đảo ngược được
- Đường lùi: Chạy /complete hoặc PLAN đợt kế từ blueprint-status khi người đồng ý
