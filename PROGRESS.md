# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: pha harden (`/complete`), chờ chữ ký §5 GO-NO-GO · Cập nhật: 2026-12-01 · Nhánh: docs/go-no-go-subject-refresh

## Đang làm
- Cổng ký xong phần máy: `release-check` mọi BLOCKER PASS, `promotion: pending_human`. `docs/ops/GO-NO-GO.md` (ứng viên v0.2.0, kết luận GO) chờ người điền §5. Dòng `subject: content` khớp `release-check` ở `c2bcf60`.
- Sổ audit: 0 🔴, 0 🟠 mở, 14 🟢 mở, SHA quét `add69d1`. `main` ở `c2bcf60`.
- PR phát hành của release-please bị tạo lại sau mỗi merge và chặn `gh pr ready` PR kế (`LOOP-STOP-031`); agent đã đóng nó mỗi lần. Khi người sẵn sàng phát hành: để PR phát hành mở, mở lại bằng tài khoản người để kích CI (PR bot không có CI), merge sau khi ký §5.

## Tiếp theo
1. Người ký §5 trong `docs/ops/GO-NO-GO.md` (tên, GO/NO-GO, ngày); nếu mã đổi thì dòng `subject` lệch, chạy `release-check` lấy dòng mới.
2. Phát hành 0.2.0 bằng PR release-please (D-009: không thêm file VERSION).
3. Backlog 🟢: DEP-001, CODE-007/008/009/011/012/013, CI-002/003, DATA-004/006/007, ARCH-001, HAR-004; docstring của `send` chưa nhắc tăng version; adapter PostgreSQL; P0 01 cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.
4. Phản hồi về khung: FB-001 đến FB-004 viết tay, FB-005 đến FB-026 tự gom (đã commit).

## Quyết định
- D-007 `merge_autonomy` L3: agent tự merge ghim head theo `pr next`, chạy cả quy trình không nhờ người chạy lệnh tay.
- D-001 SQLite sau `Store` protocol. D-003 MUST bằng bằng chứng máy. D-004 MIT và ruleset `main`. D-005 release-please. D-006 duyệt PLAN-harden. D-008 một tin trên mỗi bản hội thoại (`send` tăng version, huỷ nháp khác). D-009 cắt bản bằng release-please, không VERSION.
- Chữ ký công khai đổi (0.y.z chưa ổn định): `revise_draft` và `resolve_delivery` nhận `expected_recipient` bắt buộc; sau `send`, nháp mới viết theo version mới.
- `ai_attribution: forbid`: commit/PR không ghi tên model hay URL phiên.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup đã diễn tập) — hạn trả: trước pilot gửi thật. 22 mục MUST `[~] Không áp dụng` xét lại khi thêm mạng/env/log/tiền/publish.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `c2bcf60` · CI: xanh
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast`; `python3 .xtemplates/scripts/xt.py release-check`
- Đang chặn: chữ ký §5 GO-NO-GO (của người)
- Việc dở chưa commit: không
- Câu hỏi cần người: ký §5; có phát hành 0.2.0 không
