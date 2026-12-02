# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: pha harden xong, `promotion: approved` cho v0.2.0 · Cập nhật: 2026-12-02 · Nhánh: ci/release-please-on-demand

## Đang làm
- `release-check` mọi BLOCKER PASS, `promotion: approved`. `docs/ops/GO-NO-GO.md` (v0.2.0) đã ký §5 GO bởi agent theo ADR-0074 (D-010), `subject` `b8139046…`. Tag `v0.2.0` đã có.
- Sổ audit: 0 🔴, 0 🟠 mở, 14 🟢 mở, SHA quét `f6efa73`.
- PR #39 (release-please chạy theo yêu cầu, D-012): đã review, đang sửa hai 🟠 tài liệu của reviewer rồi merge. Quyền cho agent chạy lệnh PR đã cấp ở `.claude/settings.local.json` (L3, chặn đẩy vào `main`).

## Tiếp theo
1. Phát hành bản kế: `gh workflow run release-please.yml` mở PR, đóng rồi mở lại PR bằng tài khoản người để kích CI, merge, chạy lại workflow để tạo tag. Mã đổi sau chữ ký thì `subject` lệch: `release-check` lấy dòng mới, `release-sign` ký lại.
2. Backlog 🟢: DEP-001, CODE-007/008/009/011/012/013, CI-002/003, DATA-004/006/007, ARCH-001, HAR-004; docstring của `send` chưa nhắc tăng version; adapter PostgreSQL; P0 01 cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.
3. Chủ repo làm: secret `XT_STEWARD_TOKEN`, Dependabot security updates và secret scanning, ruleset tag. Phản hồi về khung chưa ghi: nhãn `--label v3.39.0` làm `upgrade check` báo sai; cài từ clone cục bộ làm mất xác minh nguồn (cài lại từ clone GitHub của khung).

## Quyết định
- D-007 `merge_autonomy` L3: agent tự merge ghim head theo `pr next`, chạy cả quy trình không nhờ người chạy lệnh tay.
- D-001 SQLite sau `Store` protocol. D-003 MUST bằng bằng chứng máy. D-004 MIT và ruleset `main`. D-005 release-please. D-006 duyệt PLAN-harden. D-008 một tin trên mỗi bản hội thoại (`send` tăng version, huỷ nháp khác). D-010 agent ký GO-NO-GO. D-011 thêm `VERSION`. D-012 release-please theo yêu cầu.
- Chữ ký công khai đổi (0.y.z chưa ổn định): `revise_draft` và `resolve_delivery` nhận `expected_recipient` bắt buộc; sau `send`, nháp mới viết theo version mới.
- `ai_attribution: forbid`: commit/PR không ghi tên model hay URL phiên.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup đã diễn tập) — hạn trả: trước pilot gửi thật. 22 mục MUST `[~] Không áp dụng` xét lại khi thêm mạng/env/log/tiền/publish.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `e611527` · CI: xanh
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast`; `python3 .xtemplates/scripts/xt.py release-check`
- Đang chặn: không
- Việc dở chưa commit: không (sau commit sửa #39)
- Câu hỏi cần người: không; việc chủ repo ở mục Tiếp theo 3
