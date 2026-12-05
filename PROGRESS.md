# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: pha harden; v0.2.1 đã phát hành; PLAN-harden-2026-12-05 xong T-301..T-312 · Cập nhật: 2026-12-05 · Nhánh: main

## Đang làm
- PLAN-harden-2026-12-05 (D-018): xong T-301 đến T-312 qua PR #59 đến #70 (T-310..T-312 là nợ xanh; rà delta ở `9b5e783` thêm CODE-063..065, D-022), mỗi lỗi có test đỏ trước khi sửa. Rà delta `a47d0d7..dde6272` (ba lô) và rà bản sửa `dde6272..a3ecc63` (một lượt) đều ghi vào sổ audit AUD-CODE-033 đến 062; D-019 (danh sách đóng chủ đề và số) và D-020 (bản sửa đổi, nhận nguồn). SHA quét các nhóm đã cập nhật `f71a9b2`.
- Sổ audit: 0 🔴, 0 🟠 mở; 🟢 mở: DEP-001, CODE-007/008/009/011/016/028/029 (phần còn lại), CODE-041..045, CODE-054, CI-002/003, DATA-004.
- `release-check`: còn NO-GO vì `blueprint` (BASE-SEC-002 cần `gitleaks`, BASE-DEP-007 cần `gh pr list` qua GraphQL; cả hai chỉ đỏ trong sandbox phiên cloud, CI `secrets` xanh) và `verify` (cùng hai mục). Chưa ký GO-NO-GO mới.

## Tiếp theo
1. Phát hành bản kế (README mục Phiên bản và phát hành): `gh workflow run release-please.yml`; đóng rồi mở lại PR để kích CI; sửa `VERSION` và đưa `[Unreleased]` lên đầu CHANGELOG (hai test đỏ nếu quên); merge (người, vì đổi `pyproject.toml`); sau merge: `loop verify --all`, soạn `GO-NO-GO-v<bản>.md`, merge, `release-sign`, merge chữ ký, chạy lại workflow để tạo tag.
2. Backlog 🟢: DEP-001, CODE-007/008/009/011/012/013/014, CI-002/003, DATA-004/006/007, ARCH-001, HAR-004; docstring của `send` chưa nhắc tăng version; adapter PostgreSQL; P0 01 cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.
3. Chủ repo làm: secret `XT_STEWARD_TOKEN`, Dependabot security updates và secret scanning, ruleset tag. Phản hồi về khung chưa ghi (ghi trước lần phát hành kế vì làm đổi `subject`): nhãn `--label v3.39.0` làm `upgrade check` báo sai; cài từ clone cục bộ làm mất xác minh nguồn (cài lại từ clone GitHub của khung); guard quá hạn 15 giây ở lệnh merge không đều (FB-004).

## Quyết định
- D-007 `merge_autonomy` L3: agent tự merge ghim head theo `pr next`, chạy cả quy trình không nhờ người chạy lệnh tay; PR đổi `pyproject.toml` và PR do bot mở vẫn do người merge (ngoại lệ cứng).
- D-001 SQLite sau `Store` protocol. D-003 MUST bằng bằng chứng máy. D-004 MIT và ruleset `main`. D-005 release-please, chưa publish PyPI. D-006 duyệt PLAN-harden. D-008 một tin trên mỗi bản hội thoại (`send` tăng version, huỷ nháp khác). D-010 agent ký GO-NO-GO. D-011 thêm `VERSION`. D-012 release-please theo yêu cầu.
- Chữ ký công khai đổi (0.y.z chưa ổn định): `revise_draft` và `resolve_delivery` nhận `expected_recipient` bắt buộc; sau `send`, nháp mới viết theo version mới.
- `ai_attribution: forbid`: commit/PR không ghi tên model hay URL phiên.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup đã diễn tập) — hạn trả: trước pilot gửi thật. 22 mục MUST `[~] Không áp dụng` xét lại khi thêm mạng/env/log/tiền/publish.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `bbf2dd6` · CI: xanh
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast`; `python3 .xtemplates/scripts/xt.py release-check`
- Đang chặn: không
- Việc dở chưa commit: không (sau commit PR này)
- Câu hỏi cần người: không; việc chủ repo ở mục Tiếp theo 3
