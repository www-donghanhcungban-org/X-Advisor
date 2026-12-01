# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: G1 lõi tham chiếu offline · Cập nhật: 2026-12-01 · Nhánh: chore/install-xtemplates

## Đang làm
- Cài khung X-Templates v3.39.0 (preset safe), sau đó PR riêng sửa lõi theo rà soát PR #1.

## Tiếp theo
1. Sửa lõi workflow: `resolve_delivery`, provenance của draft, giữ audit approval, từ chối draft khi human_owned, takeover/resume idempotent, lỗi miền thay KeyError, chuẩn hóa định danh (Gate: `bash .xtemplates/scripts/dev-task.sh test`)
2. Ghim SHA cho GitHub Actions trong CI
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
