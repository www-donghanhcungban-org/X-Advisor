# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: pha harden (`/complete`), đã sửa xong 8 task từ sổ audit · Cập nhật: 2026-12-01 · Nhánh: fix/t101-recipient-binding

## Đang làm
- Audit toàn bộ 2026-12-01: 0 🔴, 5 🟠, 25 🟢 (sổ `docs/ops/AUDIT-STATUS.md`, báo cáo `docs/ops/AUDIT-REPORT-2026-12-01.md`). PLAN-harden 8 task đã xong trên nhánh `fix/t101-recipient-binding` (8 commit), `loop verify --all` XANH (5 Gate, 50 lệnh kiểm blueprint). Chưa có PR cho các commit sửa mã vì PR đáy chưa merge (luật `LOOP-STOP-031`).
- Chuỗi PR cần người merge theo thứ tự: #11 (phản hồi khung) → #12 (sổ audit và PLAN-harden) → PR sửa mã (mở sau khi #12 merge, nhánh sẽ rebase).

## Tiếp theo
1. Người merge #11 rồi #12. Sau đó tôi rebase `fix/t101-recipient-binding`, mở PR nháp, ghi `đã sửa` (#PR) vào sổ audit và chạy `pr next`.
2. Người bật Settings → Actions → General → "Allow GitHub Actions to create and approve pull requests", để release-please mở PR phát hành (AUD-XFEAT-001, phần cần chủ repo). Dọn nhánh `release-please--branches--main--components--x-advisor` trên remote nếu còn commit 0.2.0 lỗi thời.
3. Sau khi PR sửa mã merge: người áp ruleset mới (thêm check `secrets`): `! gh api -X PUT repos/www-donghanhcungban-org/X-Advisor/rulesets/28466221 --input .github/rulesets/main.json`. Chỉ áp SAU khi job `secrets` đã chạy xanh trên `main`, nếu không PR sẽ treo vì chờ check chưa tồn tại.
4. Cổng ký (bước 5 của `/complete`): `/audit delta`, rà nợ review theo lô trên diff tích luỹ (hai thay đổi chạm luồng gửi: T-101, T-102), `release-check`, `GO-NO-GO.md`. Làm lại `feedback add` và `feedback collect` sau khi #11 merge (số FB sẽ đụng nhau nếu làm trước).
5. Backlog: AUD-CODE-002 (nhiều tin trên một bản hội thoại, cần quyết định thiết kế), AUD-HAR-001 (`ai_attribution`), các 🟢 còn lại; adapter PostgreSQL; P0 01 cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.

## Quyết định
- 2026-12-01 Preset `safe` (merge do người, L1) — dự án chưa có pilot, repo có một người duyệt.
- D-001 SQLite sau `Store` protocol. D-003 MUST bằng bằng chứng máy. D-004 MIT và ruleset `main`. D-005 release-please, chưa publish PyPI. D-006 duyệt PLAN-harden 2026-12-01 (docs/autopilot/DECISIONS.md).
- Chữ ký công khai đổi (bản 0.y.z chưa ổn định): `revise_draft` và `resolve_delivery` nhận `expected_recipient` bắt buộc.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup đã diễn tập) — hạn trả: trước pilot gửi thật. 22 mục MUST `[~] Không áp dụng` xét lại khi thêm mạng/env/log/tiền/publish.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `9d6854e` · CI: xanh cho PR #8, #9, #10; PR #11, #12 chưa merge
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast` → exit 0; `python3 .xtemplates/scripts/xt.py loop verify --all` → XANH; `python3 .xtemplates/scripts/xt.py audit check docs/ops/AUDIT-STATUS.md` → exit 0
- Đang chặn: quyền Actions tạo PR (chủ repo); merge PR theo chuỗi
- Việc dở chưa commit: không
- Câu hỏi cần người: merge #11, #12; bật quyền Actions; áp ruleset sau khi job `secrets` chạy xanh
