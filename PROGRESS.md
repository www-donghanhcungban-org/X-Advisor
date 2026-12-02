# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: pha harden xong cho v0.2.0 (đã ký GO, đã tag); mã đổi sau đó thuộc bản kế · Cập nhật: 2026-12-02 · Nhánh: chore/version-test-and-progress

## Đang làm
- v0.2.0: `docs/ops/GO-NO-GO.md` đã ký §5 GO bởi agent theo ADR-0074 (D-010), `subject` `b8139046…`, tag `v0.2.0` đã có. Chữ ký này gắn ứng viên v0.2.0, giữ nguyên làm bản ghi lịch sử.
- Sau chữ ký có PR #39 (release-please chạy theo yêu cầu, D-012, review sạch, `main` ở `4a748ff`) nên `subject` hiện tại là `0f57347c…`. Công cụ không cho ký lại tệp đã ký và guard cấm sửa dòng `subject` của nó: mã đổi sau v0.2.0 sẽ có GO-NO-GO riêng khi phát hành bản kế (0.2.1).
- `release-check` trên `main`: mọi BLOCKER PASS (`loop verify --all` XANH, `review_debt` sạch nhờ review của #39); `promotion` chờ GO-NO-GO của ứng viên kế.
- Sổ audit: 0 🔴, 0 🟠 mở, 14 🟢 mở, SHA quét `f6efa73`. Quyền cho agent chạy lệnh PR đã cấp ở `.claude/settings.local.json` (L3, chặn đẩy vào `main`).

## Tiếp theo
1. Phát hành bản kế (khi người muốn): `gh workflow run release-please.yml` mở PR; đóng rồi mở lại PR bằng tài khoản người để kích CI; sửa `VERSION` cho khớp `pyproject.toml` (test `test_version_file_matches_pyproject` đỏ nếu quên); soạn GO-NO-GO mới cho bản đó (`release-check`, `release-sign`); merge; chạy lại workflow để tạo tag.
2. Backlog 🟢: DEP-001, CODE-007/008/009/011/012/013, CI-002/003, DATA-004/006/007, ARCH-001, HAR-004; docstring của `send` chưa nhắc tăng version; adapter PostgreSQL; P0 01 cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.
3. Chủ repo làm: secret `XT_STEWARD_TOKEN`, Dependabot security updates và secret scanning, ruleset tag. Phản hồi về khung chưa ghi (ghi cùng đợt phát hành kế vì làm đổi `subject`): nhãn `--label v3.39.0` làm `upgrade check` báo sai; cài từ clone cục bộ làm mất xác minh nguồn (cài lại từ clone GitHub của khung).

## Quyết định
- D-007 `merge_autonomy` L3: agent tự merge ghim head theo `pr next`, chạy cả quy trình không nhờ người chạy lệnh tay.
- D-001 SQLite sau `Store` protocol. D-003 MUST bằng bằng chứng máy. D-004 MIT và ruleset `main`. D-005 release-please. D-006 duyệt PLAN-harden. D-008 một tin trên mỗi bản hội thoại (`send` tăng version, huỷ nháp khác). D-010 agent ký GO-NO-GO. D-011 thêm `VERSION`. D-012 release-please theo yêu cầu.
- Chữ ký công khai đổi (0.y.z chưa ổn định): `revise_draft` và `resolve_delivery` nhận `expected_recipient` bắt buộc; sau `send`, nháp mới viết theo version mới.
- `ai_attribution: forbid`: commit/PR không ghi tên model hay URL phiên.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup đã diễn tập) — hạn trả: trước pilot gửi thật. 22 mục MUST `[~] Không áp dụng` xét lại khi thêm mạng/env/log/tiền/publish.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `4a748ff` · CI: xanh
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast`; `python3 .xtemplates/scripts/xt.py release-check`
- Đang chặn: không
- Việc dở chưa commit: không (sau commit PR này)
- Câu hỏi cần người: có phát hành 0.2.1 không; việc chủ repo ở mục Tiếp theo 3
