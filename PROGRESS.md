# PROGRESS.md — X-Advisor

> Giai đoạn hiện tại: pha harden; v0.2.1 đã phát hành (GO ký, tag và release đã có) · Cập nhật: 2026-12-02 · Nhánh: test/changelog-unreleased-first

## Đang làm
- AUD-CODE-026 đã sửa (nhánh `fix/aud-code-026-stale-knowledge`): `SourceGuard` kiểm lại hiệu lực nguồn trích ở duyệt và gửi, test `StaleSourceTests`. Còn việc: audit delta từ SHA cũ, rà theo lô, `loop verify --all`, `release-check` rồi mới ký GO. Kho tri thức bền vẫn chưa có. Nhánh `fix/audit-green-batch-dec-2026` (xếp trên nhánh trên) đã sửa CODE-012/013/015/025/027, DATA-006/007, ARCH-001, HAR-004 và một phần CODE-029/032; sổ audit còn 12 mục 🟢 mở (cần quyết định thiết kế hoặc quyền chủ repo, xem báo cáo cuối phiên).
- v0.2.1 phát hành 2026-12-02: tag `v0.2.1` trỏ `8d39f5e`, GitHub release có. `docs/ops/GO-NO-GO-v0.2.1.md` đã ký §5 GO bởi agent theo ADR-0074 (D-010); `release-check` `promotion: approved`. Bản này không đổi `src/`, chỉ đổi quy trình phát hành và tài liệu. v0.2.0 giữ `docs/ops/GO-NO-GO.md` làm bản ghi lịch sử.
- Sổ audit: 0 🔴, 0 🟠 mở, 15 🟢 mở, SHA quét `a47d0d7`. Quyền cho agent chạy lệnh PR ở `.claude/settings.local.json` (L3, chặn đẩy vào `main`).
- Đang làm: PLAN-mvp-2026-12-02 (D-013), MVP offline mức fixture, 12 task T-201 đến T-212, bắt đầu 2026-12-02. Xong T-201 (hợp đồng `ChannelPort`, `ModelAdapter`, `ReplyProposal`), T-202 (inbox, job, lease, dead-letter, migration v2, `Advisor.ingest`), T-203 (kho tri thức có revision và hiệu lực), T-204 (validator, chủ đề bắt buộc chuyển người), T-205 (router mô hình). T-206 (outbox, `Advisor.dispatch_next`, chốt đối soát sau restore; reviewer-alt đã rà, 0 🔴). T-207 (webhook receiver, đã rà độc lập và sửa 4 🟠), T-208 (giao diện duyệt cục bộ, `Provenance.source_refs`, `Advisor.pending_drafts`). T-209 (nhật ký không bí mật, truy vết, ngân sách, cảnh báo xác thực, sao lưu và khôi phục đã giữ sẵn, D-014), T-210 (bộ chạy eval offline, dev và holdout theo hội thoại). T-211 (`Pipeline.process_next`, `demo --pipeline`) và T-212 (README, ARCHITECTURE, OPERATIONS runbook restore, ROADMAP trạng thái P0 mức fixture; README và AGENTS.md §9 đã sửa theo lease) xong. Kế tiếp: cổng ký (audit delta, rà theo lô T-209..T-212, `loop verify --all`, `release-check`). Việc cần người H-001 đến H-004 ghi cuối PLAN. Ràng buộc: thư viện chuẩn, `import x_advisor` không nạp `socket`/`http`, không `os.environ`, không URL nhúng, CLI chỉ có cờ trong `test_cli_accepts_no_secret_on_the_command_line` (T-211 phải cập nhật test đó).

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
