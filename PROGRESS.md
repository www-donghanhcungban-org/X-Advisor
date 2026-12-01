# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: G1 lõi tham chiếu offline · Cập nhật: 2026-12-01 · Nhánh: chore/blueprint-ticks-and-release

## Đang làm
- PR #1–#9 đã merge; repo public, ruleset `main` đang áp (id 28466221), Private vulnerability reporting đã bật, workflow lịch kiểm EOL và liên kết ngoài đã có.
- Nhánh này thêm release-please (D-005), tick lại các mục ruleset bị mất khi squash #8, đóng BASE-SEC-009, PRF-LIB-001; PRF-LIB-005 `[~]` vì chưa publish.
- Mọi MUST đã xử lý: 50 đạt, 22 không áp dụng, 0 chưa.

## Tiếp theo
1. Người merge PR của nhánh này. Sau đó release-please tự mở PR phát hành đầu tiên (0.1.0); merge PR đó chỉ tạo tag và GitHub release. Lưu ý: PR do `GITHUB_TOKEN` mở không tự chạy CI, nên ruleset sẽ chờ check; đóng rồi mở lại PR để CI chạy (không dùng commit rỗng), hoặc dùng PAT/GitHub App sau này.
2. Backlog: adapter PostgreSQL cùng contract test; P0 01 phạm vi nghiệp vụ cần chủ nghiệp vụ; SHOULD của blueprint (914 mục) chưa xét.
3. Khi có kênh publish: đổi PRF-LIB-005 về `[ ]`, thêm publisher OIDC và attestation.

## Quyết định
- 2026-12-01 Preset `safe` (merge do người, L1) — dự án chưa có pilot, repo có một người duyệt.
- 2026-12-01 D-001 SQLite sau `Store` protocol (ADR-0001). D-003 xử lý MUST bằng bằng chứng máy, không tick suông. D-004 MIT và ruleset `main`. D-005 release-please, chưa publish PyPI (docs/autopilot/DECISIONS.md).
- 2026-12-01 NFC chuẩn hóa văn bản người nhập ở biên, không NFKC, không chuẩn hóa định danh.
- Nợ kỹ thuật chấp nhận: `SqliteStore` không phải outbox production (không lease/retry/mã hóa/retention/backup) — hạn trả: trước pilot gửi thật. 22 mục MUST `[~] Không áp dụng` dựa trên việc lõi chưa có mạng/env/log/tiền/publish; xét lại khi thêm các thứ đó.

## Bàn giao phiên
- Commit cuối trên nhánh chính: `0e8a092` · CI: xanh cho PR #8, #9
- Lệnh kiểm nhanh: `bash .xtemplates/scripts/dev-task.sh gate-fast` → exit 0; `python3 .xtemplates/scripts/xt.py blueprint-status BLUEPRINT.md --run` → exit 0 (MUST: 50 đạt, 22 không áp dụng, 0 chưa)
- Đang chặn: không
- Việc dở chưa commit: không
- Câu hỏi cần người: merge PR của nhánh này.
