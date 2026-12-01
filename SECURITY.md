# Chính sách bảo mật

## Báo lỗ hổng

Không mở issue công khai cho lỗ hổng. Dùng báo cáo riêng tư của GitHub: tab **Security** của repository → **Report a vulnerability**.

> Trạng thái: tính năng này chỉ hoạt động khi chủ repository bật **Private vulnerability reporting** (Settings → Code security). Bản nháp này chưa chứng minh tính năng đã bật; xem mục MUST `BASE-SEC-009` trong `BLUEPRINT.md`.

Người nhận: chủ repository (xem `.github/CODEOWNERS`). Cam kết phản hồi ban đầu trong tối đa 14 ngày. Không đưa dữ liệu khách thật, token hoặc cookie vào báo cáo.

## Phạm vi

X-Advisor hiện là lõi tham chiếu offline: không có webhook, API server hay kết nối kênh thật. Các vấn đề về cách ly tenant, ràng buộc duyệt trước khi gửi, nút dừng gửi và trạng thái gửi chưa rõ kết quả đều thuộc phạm vi báo cáo.
