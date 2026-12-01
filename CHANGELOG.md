# Changelog

Định dạng theo [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/). Dự án dùng [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html); các bản `0.y.z` chưa ổn định và API có thể đổi.

## [Unreleased]

### Added
- Nền tảng offline: lõi duyệt và gửi trong bộ nhớ, danh mục deployment, provider giả lập và demo (PR #1).
- `resolve_delivery` có bằng chứng, `Provenance` gắn vào draft, lỗi miền `UnknownConversationError` và `UnknownDraftError` (PR #3).
- `Store` protocol, `InMemoryStore` và `SqliteStore` với schema có phiên bản, migration lên/xuống và giao dịch `BEGIN IMMEDIATE`; `x-advisor demo --db`.
- Cổng ruff và mypy strict; CI ghim SHA cho GitHub Actions.

### Changed
- `takeover` và `resume` idempotent; không tạo draft khi hội thoại `human_owned`; hủy nháp giữ approval và ghi lý do; định danh từ chối khoảng trắng ngoài.
- `send` ghi kết quả theo compare-and-set để không đè bản đối soát của người vận hành.

### Fixed
- Mở đồng thời một cơ sở dữ liệu SQLite mới từ nhiều tiến trình không còn lỗi `database is locked`; cơ sở dữ liệu lạ bị từ chối thay vì bị ghi đè schema.

### Security
- Nút dừng gửi mặc định bật trên cơ sở dữ liệu mới và được lưu bền.
