# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: G1 lõi tham chiếu offline · Cập nhật: 2026-12-01 · Nhánh: chore/baseline-must-v3

## Đang làm
- Đợt autopilot đã xong mọi việc tự làm được (docs/autopilot/PLAN.md, T-001…T-012). Trạng thái máy: `done-pending-human`.
- PR #1–#4 đã merge. Nhánh chore/baseline-must-v3 (T-007…T-012) là lát cuối, đã rebase lên main sau PR #4 và mở PR nháp.

## Tiếp theo
1. Người merge PR của nhánh này (đổi hook/CI/cấu hình cổng nên là ngoại lệ cứng: người merge).
2. Người xử lý 10 mục MUST đã `loop defer`: license (BASE-REPO-004), ruleset (BASE-GATE-007, BASE-REPO-008, BASE-REPO-013), private vulnerability reporting (BASE-SEC-009), Dependabot có PR trong 30 ngày (BASE-DEP-007), workflow theo lịch cho EOL và liên kết ngoài (BASE-DEP-003, BASE-DOC-006), công cụ phát hành và publish (PRF-LIB-001, PRF-LIB-005).
3. Người đổi repo sang public: guard chặn `gh repo edit --visibility`; tự chạy `! gh repo edit --visibility public --accept-visibility-change-consequences`. `.gitleaks.toml` chỉ cho phép đúng một giá trị giả trong lịch sử (không phải secret thật).
4. Backlog: adapter PostgreSQL cùng contract test; P0 01 phạm vi nghiệp vụ cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.

## Quyết định
- 2026-12-01 Preset `safe` (merge do người, L1) — dự án chưa có pilot, repo có một người duyệt.
- 2026-12-01 D-001 SQLite thư viện chuẩn sau `Store` protocol (ADR-0001). D-002 dừng ở phạm vi PLAN; D-003 thay D-002 vì Stop hook đòi xử lý MUST: làm thật mục làm được, `[~]` có điều kiện kiểm được, `loop defer` cho mục cần người (docs/autopilot/DECISIONS.md).
- 2026-12-01 NFC chuẩn hóa văn bản người nhập ở biên, không NFKC, không chuẩn hóa định danh.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup) — hạn trả: trước pilot gửi thật. 21 mục MUST `[~] Không áp dụng` dựa trên việc lõi chưa có mạng/env/log/tiền/phát hành; xét lại khi thêm các thứ đó.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `d688843` (không ghi SHA của nhánh PR) · CI: xanh cho PR #3 và #4, chưa chạy cho nhánh này
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast` → exit 0 (172 test, ruff, mypy); `python3 .xtemplates/scripts/xt.py blueprint-status BLUEPRINT.md --run` → exit 0 (MUST: 41 đạt, 21 không áp dụng, 10 chờ người)
- Đang chặn: không
- Việc dở chưa commit: không
- Câu hỏi cần người: merge PR của nhánh này; xóa các nhánh remote thừa (guard chặn tôi xóa); 10 mục MUST ở Tiếp theo mục 2; đổi repo sang public.
