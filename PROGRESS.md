# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: G1 lõi tham chiếu offline · Cập nhật: 2026-12-01 · Nhánh: feat/sqlite-persistence

## Đang làm
- Đợt autopilot "lưu trữ SQLite cho lõi" (docs/autopilot/PLAN.md): T-001…T-006 đã xong và có bằng chứng; chờ review độc lập cho T-004/T-005 rồi PR.
- PR #3 (fix/workflow-hardening-v2) đang mở, chưa merge; nhánh này xếp trên PR #3 nên chưa mở PR (LOOP-STOP-031).

## Tiếp theo
1. Review độc lập `SqliteStore` và test đua/crash (reviewer-alt), sửa phát hiện, rồi `/audit delta` cuối đợt.
2. Khi PR #3 merge: rebase feat/sqlite-persistence lên main, mở PR nháp, `xt.py pr next`.
3. Việc người: đổi repo sang public (guard chặn `gh repo edit --visibility`; người tự chạy `! gh repo edit --visibility public --accept-visibility-change-consequences`).
4. Backlog: adapter PostgreSQL cùng contract test; P0 01 phạm vi nghiệp vụ cần chủ nghiệp vụ.

## Quyết định
- 2026-12-01 Preset `safe` (merge do người, L1) — dự án chưa có pilot, repo có một người duyệt.
- 2026-12-01 D-001 SQLite thư viện chuẩn sau `Store` protocol, contract test trên cả hai store (docs/autopilot/DECISIONS.md).
- 2026-12-01 UP042 (StrEnum) bỏ qua có chủ đích: đổi kết quả `str()` của enum đang dùng.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup) — hạn trả: trước pilot gửi thật.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `712c919` (không ghi SHA của nhánh PR) · CI: xanh (PR #2)
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast` → exit 0 (112 test, ruff, mypy)
- Đang chặn: không
- Việc dở chưa commit: không
- Câu hỏi cần người: đổi repo sang public (Tiếp theo mục 3); merge PR #3.
