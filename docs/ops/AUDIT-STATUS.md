# AUDIT-STATUS — X-Advisor

> Cập nhật: 2026-12-01 · Báo cáo gần nhất: `docs/ops/AUDIT-REPORT-2026-12-01.md`

## Nhóm

| # | Mã | Nhóm | Trạng thái | SHA | Ngày | Ghi chú |
|---|---|---|---|---|---|---|
| 1 | ARCH | Kiến trúc & ranh giới | đã quét | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | Ranh giới import sạch (đo bằng grep); lint-imports chưa cài |
| 2 | SEC | Bảo mật | đã quét | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | gitleaks toàn lịch sử sạch; semgrep, osv-scanner, bandit chưa cài (chưa biết) |
| 3 | CODE | Chất lượng mã | đã quét | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | ruff và mypy xanh trong gate-fast; vulture, jscpd chưa cài |
| 4 | TEST | Kiểm thử | đã quét | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | Coverage 96% có branch; mutation 4 chốt đều có test đỏ |
| 5 | PERF | Hiệu năng | rút gọn | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | Chỉ đo thời gian suite (khoảng 1 giây) và demo; không có benchmark, k6 chưa cài |
| 6 | A11Y | A11y & UX | N/A | | | Không có UI (không có html, tsx, vue, css, android, ios) |
| 7 | DEP | Phụ thuộc | đã quét | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | Runtime không có phụ thuộc; công cụ dev xem AUD-DEP-001; pip-audit chưa chạy |
| 8 | CI | CI/CD | đã quét | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | actionlint, zizmor chưa cài; reviewer đọc tay quyền và ghim SHA |
| 9 | DOC | Tài liệu | đã quét | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | lychee chưa cài; liên kết ngoài kiểm bằng scheduled.yml |
| 10 | DATA | Dữ liệu | đã quét | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | `audit plan` đánh N/A vì không có SQL; thực tế có SqliteStore và migrations.py nên quét; ghi nhận lỗi dò của plan |
| 11 | CFG | Cấu hình & bí mật | đã quét | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | Nạp JSON deployment; fuzz 11 trường không lọt ngoại lệ |
| 12 | XFEAT | Thống nhất chéo tính năng | đã quét | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | InMemoryStore và SqliteStore lệch ở chuỗi không mã hóa UTF-8 được |
| 13 | HAR | Harness & quy trình agent | đã quét | add69d19430b85b4486ace967846a60670db9d10 | 2026-12-01 | `doctor` 0 lỗi, 1 cảnh báo sandbox |

## Phát hiện

| ID | Mức | Trạng thái | Tóm tắt | Bằng chứng | Gate | Ghi chú |
|---|---|---|---|---|---|---|
| AUD-SEC-001 | 🟠 | đã sửa | `revise_draft` và `resolve_delivery` không ràng người nhận hay tenant như `approve` và `send`: sửa được nháp và nhả trạng thái giữ do gửi chưa rõ của hội thoại khác | đo được: `workflow.py:107-123,264-287`; script tái hiện trên cả hai store, `send` với người nhận sai bị `recipient_mismatch` còn `revise_draft` và `resolve_delivery` thì qua | `PYTHONPATH=src python3 -m unittest discover -s tests -k test_revise_and_resolve_require_the_expected_recipient` | Xác minh đối kháng: tái hiện được (reviewer-alt, Opus 5.5 high). Tác động suy luận: lõi chưa có xác thực; đã sửa #14 |
| AUD-CODE-001 | 🟠 | đã sửa | Người vận hành chốt `NOT_SENT` đúng lúc sender đang gửi thì biên nhận muộn bị mất, hội thoại nhả giữ, và nháp khác gửi tiếp nên khách nhận hai tin | đo được: `workflow.py:255-261,286`; trên cả hai store `PolicyViolation('delivery_resolved_during_send')` chỉ mang `reason`, nháp ở `failed/confirmed_not_sent`, `provider_message_id` không được lưu | `PYTHONPATH=src python3 -m unittest discover -s tests -k test_late_receipt_is_kept_and_conversation_stays_held` | Xác minh đối kháng: tái hiện được. Test `test_hardening.py:158` đang khóa hành vi hiện tại mà không kiểm biên nhận; đã sửa #14 |
| AUD-XFEAT-001 | 🟠 | đã sửa | Đường phát hành hỏng: Actions không được tạo PR, nhánh release-please đã bị đẩy với đề xuất 0.2.0 chèn trên `[Unreleased]` làm test changelog đỏ, và `--version` viết cứng | đo được: `gh api repos/www-donghanhcungban-org/X-Advisor/actions/permissions/workflow` → `can_approve_pull_request_reviews:false`; log lần chạy 46635376947 có lỗi tạo PR; `__main__.py:153` | `PYTHONPATH=src python3 -m unittest tests.test_release_config` | phần mã (`--version`, test changelog) đã sửa #14; quyền Actions tạo PR đã bật (`gh api repos/www-donghanhcungban-org/X-Advisor/actions/permissions/workflow --jq .can_approve_pull_request_reviews` → true), workflow Release PR xanh và đã mở PR phát hành (#17, #19; đóng để không chặn PR sửa mã, release-please tạo lại khi cần); đã sửa #14, add69d1 |
| AUD-DATA-001 | 🟠 | đã sửa | `SqliteStore` bật WAL trước khi kiểm schema nên DB lạ hoặc quá mới vẫn bị đổi journal mode; tệp lạ có `user_version` từ 1 trở lên vẫn được mở | đo được: `sqlite_store.py:145-157,186-190`; hai reviewer cùng tái hiện: `user_version=7` bị từ chối nhưng journal `delete` thành `wal` | `PYTHONPATH=src python3 -m unittest discover -s tests` | Hai reviewer độc lập cùng thấy (SEC và DATA); đã sửa #14 |
| AUD-CODE-002 | 🟢 | đã sửa | Hai nháp cùng bản hội thoại đều gửi được, khách nhận hai tin, version không tăng | đo được: reviewer ARCH/CODE; test `test_second_approved_draft_is_cancelled_when_first_is_sent` | `PYTHONPATH=src python3 -m unittest tests.test_workflow` | Quyết định: một tin gửi được trên mỗi bản hội thoại; `send` huỷ các nháp còn lại (`superseded_by_send`) và tăng version (D-008); #16 sửa dở (thiếu nháp tạo trong lúc gửi), #20 đóng hẳn, test `test_draft_created_while_sender_runs_cannot_be_sent` |
| AUD-CODE-003 | 🟠 | đã sửa | Chuỗi chứa surrogate lẻ: `InMemoryStore` nhận, `SqliteStore` ném `UnicodeEncodeError`; hai store không cùng contract | đo được: reviewer ARCH/CODE, `domain.py:10-20`, `sqlite_store.py:278,293` | `PYTHONPATH=src python3 -m unittest discover -s tests` | Một reviewer tìm, phiên chính chưa tái hiện lại; Gate là test contract sẽ thêm cho cả hai store; đã sửa #14 |
| AUD-CI-001 | 🟢 | đã sửa | CI không có bước quét bí mật; ruleset chỉ đòi `test (3.11)` và `test (3.13)` | đo được: grep `.github/workflows` |  | đã sửa #14; check `secrets` chỉ bắt buộc sau khi người áp ruleset |
| AUD-DEP-001 | 🟢 | mở | Công cụ dev ghim phiên bản nhưng không có hash; `setuptools>=77` không có trần; Dependabot không đọc phiên bản ghim trong `run:` | đo được: `ci.yml:33,56,61`, `pyproject.toml:2` | | |
| AUD-TEST-001 | 🟢 | đã sửa | `test_repo_hygiene` duyệt cả cây làm việc nên tệp gitignore như `.coverage` làm lệnh kiểm chuẩn đỏ trên máy dev | đo được: 197 test, 1 lỗi `UnicodeDecodeError` tại `.coverage` | `PYTHONPATH=src python3 -m unittest tests.test_repo_hygiene` | Tôi tái hiện lại bằng chính lần chạy coverage ở phiên này; đã sửa #14 |
| AUD-HAR-001 | 🟢 | đã sửa | `ai_attribution` để trống nên guard không chặn commit ghi tên model, trong khi AGENTS.md nói có chặn; mọi commit đều có trailer Co-Authored-By model | đo được: `xt.yaml:88`, `git log` | `grep -n '^ai_attribution: forbid' xt.yaml` | Đặt `forbid` theo AGENTS.md §4 (luật dự án thắng nhắc nhở attribution mặc định của công cụ); commit từ nay không ghi trailer model; #18 |
| AUD-HAR-002 | 🟢 | đã sửa | AGENTS.md ghi "chưa có BLUEPRINT.md", thực tế đã có (`profile: library-sdk`, quy mô S) | đo được: `sed -n 1,10p BLUEPRINT.md` |  | đã sửa #14 |
| AUD-HAR-003 | 🟢 | đã sửa | PROGRESS.md cũ so với repo (nhánh, số PR, commit cuối, bước tiếp theo về release-please) | đo được: `git log main`, `gh pr list` | `grep -n "$(git rev-parse --short origin/main)" PROGRESS.md` | Cập nhật PROGRESS.md; #18 |
| AUD-DOC-001 | 🟢 | đã sửa | `SECURITY.md:7` còn ghi bản nháp chưa chứng minh tính năng đã bật, trong khi API trả `true` | đo được: `gh api repos/www-donghanhcungban-org/X-Advisor/private-vulnerability-reporting` → `enabled:true` |  | đã sửa #14 |
| AUD-DOC-002 | 🟢 | đã sửa | `README.md:104` nói lưu bền vững cho `resolve_delivery` chưa triển khai, thực tế SqliteStore lưu `resolution_json` | đo được: `migrations.py:76`, `sqlite_store.py:113-126` |  | đã sửa #14 |
| AUD-CFG-001 | 🟢 | đã sửa | JSON registry cho khóa trùng thì khóa sau thắng; `allowed_tenants` nhận dict | đo được: `models.py:194-210` |  | đã sửa #14 |
| AUD-CFG-002 | 🟢 | chấp nhận | `local_only` dựa vào `execution_location` do người vận hành tự khai | đo được: `models.py:122,137` | | Lựa chọn thiết kế đã ghi ở config mẫu · chủ: chủ dự án · hạn: 2027-03-01 |
| AUD-CODE-004 | 🟢 | đã sửa | Nội dung chỉ có ký tự không hiển thị hoặc chứa NUL vẫn được duyệt và gửi | đo được: `domain.py:10-12` |  | đã sửa #14 |
| AUD-CODE-005 | 🟢 | đã sửa | `expected_conversation_version=True` qua được khi version là 1 | đo được: `workflow.py:93,118,146` |  | đã sửa #14 |
| AUD-CODE-006 | 🟢 | đã sửa | `resolve_delivery(NOT_SENT, provider_message_id=...)` bỏ id mà không báo | đo được: `workflow.py:298-304` |  | đã sửa #14 |
| AUD-CODE-007 | 🟢 | mở | `local_only` chỉ được kiểm lại trong `MockProvider.generate`; Protocol không bắt buộc | suy luận: `workflow.py:76-105`, `providers.py:45-49` | | |
| AUD-CI-002 | 🟢 | mở | CODEOWNERS đòi chủ dự án review nhưng ruleset để `require_code_owner_review:false` | đo được: `.github/CODEOWNERS:1`, `rulesets/main.json:18-22` |  | Từ khi `merge_autonomy: L3` (D-007) không còn người merge mặc định; đỡ bằng review AI ở head cho PR chạm cổng (ADR-0095). Muốn giữ người: thêm glob vào `merge_risk_paths` |
| AUD-XFEAT-002 | 🟢 | đã sửa | `SqliteStore`, `migrate`, `MigrationError`, `SchemaTooNewError` không có trong `__all__` và `docs/api-report.txt` | đo được: grep |  | đã sửa #14 |
| AUD-DATA-002 | 🟢 | đã sửa | Danh sách trạng thái trong `CHECK` lặp lại enum `DraftState` không có test buộc khớp | đo được: `migrations.py:19`, `domain.py:78` | `PYTHONPATH=src python3 -m unittest tests.test_audit_green_batch` | Test buộc khớp; #18 |
| AUD-DATA-003 | 🟢 | đã sửa | Kết nối `autocommit=True` bị từ chối kèm thông báo sai | đo được: `migrations.py:127` | `PYTHONPATH=src python3 -m unittest tests.test_audit_green_batch` | Nhận `autocommit=True` (Python 3.12+); #18 |
| AUD-DATA-004 | 🟢 | mở | `ORDER BY rowid` trên bảng khóa TEXT có thể lệch thứ tự sau VACUUM | suy luận: `sqlite_store.py:325` | | |
| AUD-DATA-005 | 🟢 | đã sửa | Chưa có hướng dẫn sao lưu SQLite chế độ WAL | suy luận: `README.md:100`, `docs/OPERATIONS.md` |  | đã sửa #14 |
| AUD-DOC-003 | 🟢 | đã sửa | `README.md:42` liệt kê database là việc tiếp theo trong khi SqliteStore đã có | suy luận: `README.md:37,42,100` |  | đã sửa #14 |
| AUD-DOC-004 | 🟢 | đã sửa | `docs/autopilot/PLAN.md` viết kill switch mặc định tắt, README viết nút dừng gửi mặc định bật | đo được: `PLAN.md:10,52` |  | Mã an toàn; chỉ thuật ngữ ngược; đã sửa #14 |
| AUD-DOC-005 | 🟢 | đã sửa | ADR-0001 có nguồn SQLite STRICT ghi chưa kiểm lại ngày | đo được: `docs/adr/0001-sqlite-sau-store-protocol.md:29` |  | đã sửa #14 |
| AUD-CODE-008 | 🟢 | mở | Kết quả mơ hồ (ngoại lệ lạ, timeout) đến muộn sau khi người vận hành chốt `NOT_SENT` vẫn nhả giữ hội thoại, ngược nguyên tắc "chưa rõ thì giữ" | đo được: reviewer PR #14, `workflow.py` nhánh `delivery_resolved_during_send` | | Lựa chọn có ghi ở docstring; cần quyết định thiết kế |
| AUD-CODE-009 | 🟢 | mở | Sau biên nhận muộn, `resolve_delivery(SENT)` ghi đè `resolution` NOT_SENT cũ nên mất dấu người đã chốt sai; chốt NOT_SENT lần nữa thì `provider_message_id` nằm trên nháp FAILED | đo được: reviewer PR #14, `workflow.py` `resolve_delivery` | | Cần lưu lịch sử đối soát (nhiều bản ghi) |
| AUD-CODE-010 | 🟢 | đã sửa | Chuỗi chỉ gồm dấu tổ hợp hoặc chỉ VS16 vẫn được nhận dù không hiển thị gì | đo được: reviewer PR #14, `domain.py` `require_clean_text` | `PYTHONPATH=src python3 -m unittest tests.test_audit_green_batch` | Coi Mn/Me/Mc là rỗng khi đứng một mình; #18 |
| AUD-ARCH-001 | 🟢 | mở | Không có test giữ ranh giới import giữa các module | suy luận: grep import | | Ranh giới hiện sạch |
| AUD-HAR-004 | 🟢 | mở | `delivery_phase: harden` trong khi PROGRESS ghi giai đoạn G1 | chưa biết: `xt.yaml:44`, `PROGRESS.md:3` | | |
| AUD-CODE-011 | 🟢 | mở | Mã nhà cung cấp do người vận hành nhập ghi đè mã thật từ biên nhận muộn khi `resolve_delivery(SENT)` | đo được: reviewer cổng ký 2026-12-01, `workflow.py` `resolve_delivery` | | Cùng vùng AUD-CODE-009 |
| AUD-CODE-012 | 🟢 | mở | `SendReceipt.provider_message_id` và `event_id` nhận surrogate lẻ; InMemory nhận, SQLite ném `UnicodeEncodeError` sau khi tin đã đi (nháp kẹt `sending`, hội thoại bị giữ) | đo được: reviewer cổng ký, `domain.py` `SendReceipt`, `InboundEvent` | | Dùng `require_clean_text` cho hai trường |
| AUD-CODE-013 | 🟢 | mở | `require_clean_text` vẫn nhận ký tự điều khiển (Cc), HANGUL FILLER (U+3164), BRAILLE BLANK (U+2800) | đo được: reviewer cổng ký, `domain.py:34` | | Danh sách chặn nhỏ hoặc thu hẹp docstring |
| AUD-DATA-006 | 🟢 | mở | Kiểm `_EXPECTED_TABLES` đếm cả view/index trong `sqlite_master`; tệp lạ có view trùng tên vẫn được mở và đổi sang WAL | đo được: reviewer cổng ký, `sqlite_store.py:160,170` | | Thêm `type = 'table'`; tập bảng cố định theo v1 |
| AUD-DATA-007 | 🟢 | mở | `migrate()` gọi trực tiếp với `user_version` âm chạy migration cuối danh sách (đã rollback) | đo được: reviewer cổng ký, `migrations.py:154` | | `SqliteStore` đã chặn số âm |
| AUD-CI-003 | 🟢 | mở | Check bắt buộc của ruleset không ghim `integration_id`; người có quyền ghi tự đăng status `secrets` được | đo được: reviewer cổng ký, `.github/rulesets/main.json:29` | | Ghim GitHub Actions (15368) |
