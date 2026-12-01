# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: G1 lõi tham chiếu offline · Cập nhật: 2026-12-01 · Nhánh: feat/sqlite-persistence-v2

## Đang làm
- PR lưu trữ SQLite cho lõi (docs/autopilot/PLAN.md T-001…T-006, đã qua review độc lập và sửa phát hiện). Nhánh xếp trên main sau khi PR #3 merge.
- Nhánh kế: chore/baseline-must-v2 (T-007…T-012, sàn MUST của blueprint) xếp trên nhánh này; mở PR sau khi PR này merge (LOOP-STOP-031).

## Tiếp theo
1. Người merge PR này; sau đó rebase chore/baseline-must-v2 lên main và mở PR.
2. Việc người: đổi repo sang public (guard chặn `gh repo edit --visibility`; người tự chạy `! gh repo edit --visibility public --accept-visibility-change-consequences`).
3. Backlog: adapter PostgreSQL cùng contract test; P0 01 phạm vi nghiệp vụ cần chủ nghiệp vụ.

## Quyết định
- 2026-12-01 Preset `safe` (merge do người, L1) — dự án chưa có pilot, repo có một người duyệt.
- 2026-12-01 D-001 SQLite thư viện chuẩn sau `Store` protocol, contract test trên cả hai store (docs/autopilot/DECISIONS.md).
- 2026-12-01 UP042 (StrEnum) bỏ qua có chủ đích: đổi kết quả `str()` của enum đang dùng.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup) — hạn trả: trước pilot gửi thật.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `5cf7e19` (không ghi SHA của nhánh PR) · CI: chưa chạy cho nhánh này
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast` → exit 0 (119 test, ruff, mypy)
- Đang chặn: không
- Việc dở chưa commit: không
- Câu hỏi cần người: merge PR này; đổi repo sang public.
