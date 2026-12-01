# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: pha harden (`/complete`), cổng ký bước 5: còn `GO-NO-GO.md` · Cập nhật: 2026-12-01 · Nhánh: chore/sign-gate-final

## Đang làm
- Sổ audit 2026-12-01: 0 🔴, 0 🟠 mở, 14 🟢 mở. SHA quét mới `add69d1` (audit delta xong: hai reviewer-alt rà diff tích luỹ từ `9d6854e`, một 🟠 đã sửa ở #20, D-008).
- `main` ở `add69d1`; PR #8–#20 đã merge hoặc đóng. PR phát hành của release-please (#17, #19) đã đóng để không chặn PR sửa mã; nó tạo lại khi `main` có commit mới, và PR bot không có CI.
- `loop verify --all` XANH; `release-check` chỉ còn phụ thuộc sổ (PR này sửa) và `GO-NO-GO.md`.

## Tiếp theo
1. Merge PR sổ audit này (agent tự làm theo `pr next`, L3), chạy lại `release-check`.
2. `GO-NO-GO.md` theo mẫu `<FW>/templates/GO-NO-GO.md` (máy điền phần máy); dòng ký §5 là của chủ dự án. Sau đó `feedback add` (guard quá hạn khi quét `gh api …/merge`, bộ phân loại Auto chặn merge lần đầu) và `feedback collect`.
3. Release-please: khi muốn phát hành, người mở lại PR phát hành bằng tài khoản của mình để kích CI (hoặc dùng PAT/GitHub App cho workflow).
4. Backlog 🟢: DEP-001, CODE-007/008/009/011/012/013, CI-002/003, DATA-004/006/007, ARCH-001, HAR-004; docstring của `send` chưa nhắc tăng version; adapter PostgreSQL; P0 01 cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.

## Quyết định
- 2026-12-01 Preset `safe`, sau đó D-007 nâng `merge_autonomy` lên L3 (agent tự merge ghim head).
- D-001 SQLite sau `Store` protocol. D-003 MUST bằng bằng chứng máy. D-004 MIT và ruleset `main` (đòi `secrets`, `test 3.11`, `test 3.13`). D-005 release-please, chưa publish PyPI. D-006 duyệt PLAN-harden. D-008 một tin trên mỗi bản hội thoại: `send` tăng version và huỷ nháp khác.
- Chữ ký công khai đổi (bản 0.y.z chưa ổn định): `revise_draft` và `resolve_delivery` nhận `expected_recipient` bắt buộc; sau `send`, nháp mới phải viết theo version mới.
- `ai_attribution: forbid`: commit/PR không ghi tên model hay URL phiên.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup đã diễn tập) — hạn trả: trước pilot gửi thật. 22 mục MUST `[~] Không áp dụng` xét lại khi thêm mạng/env/log/tiền/publish.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `add69d1` · CI: xanh
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast` → exit 0; `python3 .xtemplates/scripts/xt.py audit check --strict docs/ops/AUDIT-STATUS.md` → exit 0; `python3 .xtemplates/scripts/xt.py release-check`
- Đang chặn: chữ ký §5 GO-NO-GO (của người)
- Việc dở chưa commit: không (sau khi commit PR sổ audit)
- Câu hỏi cần người: ký §5 khi `release-check` GO; quyết định có phát hành 0.2.0 không
