# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: pha harden (`/complete`), đang dọn 🟢 còn lại của sổ audit · Cập nhật: 2026-12-01 · Nhánh: fix/audit-green-batch-2

## Đang làm
- Sổ audit 2026-12-01 (`docs/ops/AUDIT-STATUS.md`): 0 🔴, 1 🟠 mở (AUD-XFEAT-001, phần cần chủ repo), 🟢 còn mở ít hơn trước. Mọi PR #8–#14 đã merge vào `main` (commit `ec2cada`).
- Release-please đã mở PR #17 (phát hành 0.2.0): CHƯA merge, chờ cổng ký (`/audit delta`, `release-check`, `GO-NO-GO.md`).
- Chuỗi PR nháp, merge theo thứ tự số nhỏ trước: #15 (phản hồi FB-003 về guard, CI xanh) → #16 (AUD-CODE-002: `send` huỷ nháp còn lại, CI xanh) → #18 (lô 🟢: AUD-HAR-001/003, DATA-002/003, CODE-010; nhánh `fix/audit-green-batch-2`, chưa mở PR vì #16 chưa merge, `LOOP-STOP-031`).

## Tiếp theo
1. Người merge #15 rồi #16. Sau đó tôi rebase `fix/audit-green-batch-2`, mở PR nháp (số dự kiến #18, các dòng sổ đã ghi #18 — sửa nếu số khác).
2. Quyền Actions tạo PR đã bật (xác minh 2026-12-01); chạy lại workflow xanh và mở #17. AUD-XFEAT-001 đóng khi #17 xử lý xong (merge sau cổng ký hoặc đóng).
3. Người áp ruleset mới (thêm check `secrets`): `! gh api -X PUT repos/www-donghanhcungban-org/X-Advisor/rulesets/28466221 --input .github/rulesets/main.json`. Chỉ áp SAU khi job `secrets` đã chạy xanh trên `main` (đã xanh trên PR #16).
4. Cổng ký (bước 5 của `/complete`): `/audit delta`, rà nợ review theo lô trên diff tích luỹ (T-101, T-102, AUD-CODE-002 chạm luồng gửi), `release-check`, `GO-NO-GO.md`; làm lại `feedback add` và `feedback collect`.
5. Backlog: các 🟢 còn mở (DEP-001, CODE-007/008/009, CI-002, DATA-004, ARCH-001, HAR-004); adapter PostgreSQL; P0 01 cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.

## Quyết định
- 2026-12-01 Preset `safe`, sau đó D-007 nâng `merge_autonomy` lên L3.
- D-001 SQLite sau `Store` protocol. D-003 MUST bằng bằng chứng máy. D-004 MIT và ruleset `main`. D-005 release-please, chưa publish PyPI. D-006 duyệt PLAN-harden (docs/autopilot/DECISIONS.md).
- Chữ ký công khai đổi (bản 0.y.z chưa ổn định): `revise_draft` và `resolve_delivery` nhận `expected_recipient` bắt buộc.
- Một tin gửi được trên mỗi bản hội thoại: `send` huỷ nháp chưa gửi khác (`superseded_by_send`, #16). Chưa ghi `loop decide`.
- `ai_attribution: forbid` (AUD-HAR-001): commit/PR không ghi tên model hay URL phiên.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup đã diễn tập) — hạn trả: trước pilot gửi thật. 22 mục MUST `[~] Không áp dụng` xét lại khi thêm mạng/env/log/tiền/publish.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `ec2cada` · CI: xanh cho PR #15, #16
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast` → exit 0; `python3 .xtemplates/scripts/xt.py audit check docs/ops/AUDIT-STATUS.md` → exit 0
- Đang chặn: quyền Actions tạo PR (chủ repo); merge #15, #16
- Việc dở chưa commit: lô 🟢 trên nhánh `fix/audit-green-batch-2` (sửa xong, đang commit)
- Câu hỏi cần người: merge #15, #16; bật quyền Actions; áp ruleset
