# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: G1 lõi tham chiếu offline · Cập nhật: 2026-12-01 · Nhánh: chore/license-and-ruleset

## Đang làm
- PR #1–#5 đã merge, repo đã public, các nhánh thừa đã xóa. Nhánh này thêm LICENSE (MIT, D-004) và ruleset của `main` dạng mã (`.github/rulesets/main.json`).
- Dependabot đã mở PR #6 (checkout 7.0.1) và #7 (setup-python 7.1.0), CI xanh; chờ người merge vì đổi workflow.

## Tiếp theo
1. Người áp ruleset (guard chặn tôi gọi API tạo ruleset): `! gh api -X POST repos/www-donghanhcungban-org/X-Advisor/rulesets --input .github/rulesets/main.json`. Sau đó đóng BASE-GATE-007, BASE-REPO-008, BASE-REPO-013 bằng lệnh Kiểm đọc ruleset qua API.
2. Người bật Private vulnerability reporting (Settings → Code security), rồi đóng BASE-SEC-009.
3. Còn chờ người: workflow theo lịch cho EOL và liên kết ngoài (BASE-DEP-003, BASE-DOC-006), công cụ phát hành và publish (PRF-LIB-001, PRF-LIB-005).
4. Backlog: adapter PostgreSQL cùng contract test; P0 01 phạm vi nghiệp vụ cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.

## Quyết định
- 2026-12-01 Preset `safe` (merge do người, L1) — dự án chưa có pilot, repo có một người duyệt.
- 2026-12-01 D-001 SQLite sau `Store` protocol (ADR-0001). D-003 xử lý MUST bằng bằng chứng máy, không tick suông. D-004 MIT như X-Templates và ruleset `main` (docs/autopilot/DECISIONS.md).
- 2026-12-01 NFC chuẩn hóa văn bản người nhập ở biên, không NFKC, không chuẩn hóa định danh.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup) — hạn trả: trước pilot gửi thật. 21 mục MUST `[~] Không áp dụng` dựa trên việc lõi chưa có mạng/env/log/tiền/phát hành; xét lại khi thêm các thứ đó.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `5ce4bfd` (không ghi SHA của nhánh PR) · CI: xanh cho PR #5, #6, #7
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast` → exit 0; `python3 .xtemplates/scripts/xt.py blueprint-status BLUEPRINT.md --run` → exit 0 (MUST: 43 đạt, 21 không áp dụng, 8 chờ người)
- Đang chặn: không
- Việc dở chưa commit: không
- Câu hỏi cần người: áp ruleset; bật vulnerability reporting; merge PR của nhánh này, #6 và #7.
