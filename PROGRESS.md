# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: pha harden (`/complete`), cổng ký bước 5 đang chạy · Cập nhật: 2026-12-01 · Nhánh: chore/sign-gate-2026-12-01

## Đang làm
- Cổng ký: `loop verify --all` XANH trên `8dd1042`; hai reviewer-alt rà diff tích luỹ từ `9d6854e`: không 🔴, một 🟠 (AUD-CODE-002 chưa đóng hẳn) đã sửa trong PR #20 (nhánh này); release-please tạo lại PR phát hành thành #19 (chưa merge, không có CI), thêm 6 🟢 vào sổ (CODE-011/012/013, DATA-006/007, CI-003).
- Còn thiếu để GO: PR #20 merge, audit delta cập nhật SHA quét, `release-check`, `GO-NO-GO.md` (người ký §5), `feedback add`/`collect`.
- `main` ở `8dd1042`; PR #8–#18 đã merge. PR #17 (release 0.2.0) đã đóng để khỏi chặn #18; release-please tạo lại sau.

## Tiếp theo
1. Mở PR #20 nháp (nhánh này), `pr next`, người merge (guard quá hạn khi quét `gh api …/merge`: người tự chạy lệnh ghim head).
2. Sau merge: `/audit delta` ghi SHA quét mới, `release-check`; AUD-XFEAT-001 đóng khi release-please tạo lại PR phát hành và nó xử lý được (PR bot không có CI: người mở lại PR để kích CI).
3. `GO-NO-GO.md` theo mẫu, người ký §5; sau đó `feedback add` (guard quá hạn khi quét lệnh merge, lần ba) và `feedback collect`.
4. Backlog: 🟢 còn mở (DEP-001, CODE-007/008/009/011/012/013, CI-002/003, DATA-004/006/007, ARCH-001, HAR-004); adapter PostgreSQL; P0 01 cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.
5. Hai 🟢 nhỏ của review #18: lệnh kiểm AUD-HAR-003 sẽ đỏ khi `main` có commit mới (dấu PROGRESS cần cập nhật, không phải hồi quy).

## Quyết định
- 2026-12-01 Preset `safe`, sau đó D-007 nâng `merge_autonomy` lên L3.
- D-001 SQLite sau `Store` protocol. D-003 MUST bằng bằng chứng máy. D-004 MIT và ruleset `main`. D-005 release-please, chưa publish PyPI. D-006 duyệt PLAN-harden. D-008 một tin trên mỗi bản hội thoại: `send` tăng version và huỷ nháp khác (docs/autopilot/DECISIONS.md).
- Chữ ký công khai đổi (bản 0.y.z chưa ổn định): `revise_draft` và `resolve_delivery` nhận `expected_recipient` bắt buộc; sau `send`, nháp mới phải viết theo version mới.
- `ai_attribution: forbid` (AUD-HAR-001): commit/PR không ghi tên model hay URL phiên.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup đã diễn tập) — hạn trả: trước pilot gửi thật. 22 mục MUST `[~] Không áp dụng` xét lại khi thêm mạng/env/log/tiền/publish.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `8dd1042` · CI: xanh cho #18
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast` → exit 0; `python3 .xtemplates/scripts/xt.py audit check docs/ops/AUDIT-STATUS.md` → exit 0
- Đang chặn: guard quá hạn khi quét `gh api …/merge` (người tự chạy merge); chữ ký §5 GO-NO-GO là của người
- Việc dở chưa commit: sửa `send` + test + sổ + PROGRESS trên nhánh này (đang commit)
- Câu hỏi cần người: merge #20; ký §5 khi `release-check` GO
