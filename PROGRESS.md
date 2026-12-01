# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: pha harden (`/complete`), đang ở cổng ký · Cập nhật: 2026-12-01 · Nhánh: fix/audit-green-batch-3

## Đang làm
- Sổ audit 2026-12-01 (`docs/ops/AUDIT-STATUS.md`): 0 🔴, 1 🟠 mở (AUD-XFEAT-001), 🟢 còn mở ít. `main` ở `e3bc75a`; PR #8–#16 đã merge.
- PR #17 (release-please, phát hành 0.2.0): đang mở, CHƯA merge, chưa có check nào (PR do bot tạo không kích CI). Chờ cổng ký.
- PR #18 (lô 🟢: AUD-HAR-001/003, DATA-002/003, CODE-010; nhánh `fix/audit-green-batch-3`): nháp, CI xanh, reviewer độc lập không thấy 🔴. Chưa `gh pr ready` vì #17 có số nhỏ hơn (`LOOP-STOP-031`); xem `xt.py pr next --pr 18`.

## Tiếp theo
1. Xử lý #18 theo `pr next`, người merge. Quyết định số phận #17 (đề nghị: không merge trước khi cổng ký GO; mở lại PR bằng tài khoản người để kích CI).
2. Cổng ký (bước 5 của `/complete`) sau khi #18 merge: `/audit delta`, rà nợ review theo lô trên diff tích luỹ (T-101, T-102, AUD-CODE-002 chạm luồng gửi), `loop verify --all`, `release-check`, `GO-NO-GO.md` (người ký §5); làm lại `feedback add` và `feedback collect`.
3. AUD-XFEAT-001 đóng khi #17 được xử lý (quyền Actions tạo PR đã bật, release-please đã mở #17).
4. Backlog: 🟢 còn mở (DEP-001, CODE-007/008/009, CI-002, DATA-004, ARCH-001, HAR-004, ký tự trống nhóm Lo/So như U+3164, U+2800); adapter PostgreSQL; P0 01 cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.
5. Ruleset `main` đã áp (đòi `secrets`, `test 3.11`, `test 3.13`, nhánh phải theo `main`).

## Quyết định
- 2026-12-01 Preset `safe`, sau đó D-007 nâng `merge_autonomy` lên L3.
- D-001 SQLite sau `Store` protocol. D-003 MUST bằng bằng chứng máy. D-004 MIT và ruleset `main`. D-005 release-please, chưa publish PyPI. D-006 duyệt PLAN-harden (docs/autopilot/DECISIONS.md).
- Chữ ký công khai đổi (bản 0.y.z chưa ổn định): `revise_draft` và `resolve_delivery` nhận `expected_recipient` bắt buộc.
- Một tin gửi được trên mỗi bản hội thoại: `send` huỷ nháp chưa gửi khác (`superseded_by_send`, #16). Chưa ghi `loop decide`.
- `ai_attribution: forbid` (AUD-HAR-001): commit/PR không ghi tên model hay URL phiên.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup đã diễn tập) — hạn trả: trước pilot gửi thật. 22 mục MUST `[~] Không áp dụng` xét lại khi thêm mạng/env/log/tiền/publish.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `e3bc75a` · CI: xanh cho PR #18; #17 chưa có check
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast` → exit 0; `python3 .xtemplates/scripts/xt.py audit check docs/ops/AUDIT-STATUS.md` → exit 0
- Đang chặn: số phận #17; guard quá hạn khi quét `gh api …/merge` (người tự chạy merge, xem feedback FB-002/FB-003)
- Việc dở chưa commit: không
- Câu hỏi cần người: xử lý #17; merge #18 khi `pr next` cho phép
