# Chính sách bảo mật

## Báo lỗ hổng

Không mở issue công khai cho lỗ hổng. Dùng báo cáo riêng tư của GitHub: tab **Security** của repository → **Report a vulnerability**.

> Trạng thái: **Private vulnerability reporting** đã bật (kiểm bằng API GitHub ngày 2026-12-01; lệnh kiểm nằm ở mục MUST `BASE-SEC-009` trong `BLUEPRINT.md`). Nếu tab Security không có nút báo cáo, tính năng đã bị tắt: hãy báo cho chủ repository.

Người nhận: chủ repository (xem `.github/CODEOWNERS`). Cam kết phản hồi ban đầu trong tối đa 14 ngày. Không đưa dữ liệu khách thật, token hoặc cookie vào báo cáo.

## Phạm vi

X-Advisor hiện là lõi tham chiếu offline: không có webhook, API server hay kết nối kênh thật. Các vấn đề về cách ly tenant, ràng buộc duyệt trước khi gửi, nút dừng gửi và trạng thái gửi chưa rõ kết quả đều thuộc phạm vi báo cáo.
