# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: G1 lõi tham chiếu offline · Cập nhật: 2026-12-01 · Nhánh: fix/workflow-hardening

## Đang làm
- PR sửa lõi theo rà soát PR #1 (nhánh fix/workflow-hardening, xếp trên chore/install-xtemplates): `resolve_delivery`, provenance, giữ audit approval, takeover/resume idempotent, lỗi miền, định danh chặt, ghim SHA CI. Mở PR sau khi PR cài khung được merge.

## Tiếp theo
1. Mở PR cho fix/workflow-hardening khi PR cài khung đã merge (Gate: `bash .xtemplates/scripts/dev-task.sh test`)
2. Thêm lint/typecheck (ruff, mypy) và chỉ mục theo hội thoại cho `_validate`
3. P0 01–03 trong `docs/ROADMAP.md`: phạm vi nghiệp vụ, schema/migration, lưu trữ bền vững

## Quyết định
- 2026-12-01 Chọn preset `safe` (merge do người, L1) — lý do: dự án chưa có pilot, repo công khai chỉ có một người duyệt.
- Nợ kỹ thuật chấp nhận: chưa có lint/typecheck (lõi chỉ dùng thư viện chuẩn) — hạn trả: trước khi thêm connector thật.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `815679c` · CI: xanh (PR #1)
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh test` → exit 0 (41 test)
- Đang chặn: không
- Việc dở chưa commit: không
- Câu hỏi cần người: không
