# AUDIT-STATUS — X-Advisor

> Cập nhật: 2026-12-01 · Báo cáo gần nhất: `docs/ops/AUDIT-REPORT-2026-12-01.md`

## Nhóm

| # | Mã | Nhóm | Trạng thái | SHA | Ngày | Ghi chú |
|---|---|---|---|---|---|---|
| 1 | ARCH | Kiến trúc & ranh giới | đã quét | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | Ranh giới import sạch (đo bằng grep); lint-imports chưa cài |
| 2 | SEC | Bảo mật | đã quét | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | gitleaks toàn lịch sử sạch; semgrep, osv-scanner, bandit chưa cài (chưa biết) |
| 3 | CODE | Chất lượng mã | đã quét | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | ruff và mypy xanh trong gate-fast; vulture, jscpd chưa cài |
| 4 | TEST | Kiểm thử | đã quét | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | Coverage 96% có branch; mutation 4 chốt đều có test đỏ |
| 5 | PERF | Hiệu năng | rút gọn | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | Chỉ đo thời gian suite (khoảng 1 giây) và demo; không có benchmark, k6 chưa cài |
| 6 | A11Y | A11y & UX | N/A | | | Không có UI (không có html, tsx, vue, css, android, ios) |
| 7 | DEP | Phụ thuộc | đã quét | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | Runtime không có phụ thuộc; công cụ dev xem AUD-DEP-001; pip-audit chưa chạy |
| 8 | CI | CI/CD | đã quét | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | actionlint, zizmor chưa cài; reviewer đọc tay quyền và ghim SHA |
| 9 | DOC | Tài liệu | đã quét | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | lychee chưa cài; liên kết ngoài kiểm bằng scheduled.yml |
| 10 | DATA | Dữ liệu | đã quét | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | `audit plan` đánh N/A vì không có SQL; thực tế có SqliteStore và migrations.py nên quét; ghi nhận lỗi dò của plan |
| 11 | CFG | Cấu hình & bí mật | đã quét | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | Nạp JSON deployment; fuzz 11 trường không lọt ngoại lệ |
| 12 | XFEAT | Thống nhất chéo tính năng | đã quét | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | InMemoryStore và SqliteStore lệch ở chuỗi không mã hóa UTF-8 được |
| 13 | HAR | Harness & quy trình agent | đã quét | 9d6854e53601cd2737f5c386f095ab32257ae282 | 2026-12-01 | `doctor` 0 lỗi, 1 cảnh báo sandbox |

## Phát hiện

| ID | Mức | Trạng thái | Tóm tắt | Bằng chứng | Gate | Ghi chú |
|---|---|---|---|---|---|---|
| AUD-SEC-001 | 🟠 | mở | `revise_draft` và `resolve_delivery` không ràng người nhận hay tenant như `approve` và `send`: sửa được nháp và nhả trạng thái giữ do gửi chưa rõ của hội thoại khác | đo được: `workflow.py:107-123,264-287`; script tái hiện trên cả hai store, `send` với người nhận sai bị `recipient_mismatch` còn `revise_draft` và `resolve_delivery` thì qua | `PYTHONPATH=src python3 -m unittest tests.test_hardening.HardeningTests.test_revise_and_resolve_require_the_expected_recipient` | Xác minh đối kháng: tái hiện được (reviewer-alt, Opus 5.5 high). Tác động suy luận: lõi chưa có xác thực |
| AUD-CODE-001 | 🟠 | mở | Người vận hành chốt `NOT_SENT` đúng lúc sender đang gửi thì biên nhận muộn bị mất, hội thoại nhả giữ, và nháp khác gửi tiếp nên khách nhận hai tin | đo được: `workflow.py:255-261,286`; trên cả hai store `PolicyViolation('delivery_resolved_during_send')` chỉ mang `reason`, nháp ở `failed/confirmed_not_sent`, `provider_message_id` không được lưu | `PYTHONPATH=src python3 -m unittest tests.test_hardening.HardeningTests.test_late_receipt_is_kept_and_conversation_stays_held` | Xác minh đối kháng: tái hiện được. Test `test_hardening.py:158` đang khóa hành vi hiện tại mà không kiểm biên nhận |
| AUD-XFEAT-001 | 🟠 | mở | Đường phát hành hỏng: Actions không được tạo PR, nhánh release-please đã bị đẩy với đề xuất 0.2.0 chèn trên `[Unreleased]` làm test changelog đỏ, và `--version` viết cứng | đo được: `gh api repos/www-donghanhcungban-org/X-Advisor/actions/permissions/workflow` → `can_approve_pull_request_reviews:false`; log lần chạy 46635376947 có lỗi tạo PR; `__main__.py:153` | `PYTHONPATH=src python3 -m unittest tests.test_release_config` | Phần quyền Actions cần chủ repo (loop defer); phần `--version` và `extra-files` sửa được. Phiên chính kiểm lại trực tiếp bằng gh |
| AUD-DATA-001 | 🟠 | mở | `SqliteStore` bật WAL trước khi kiểm schema nên DB lạ hoặc quá mới vẫn bị đổi journal mode; tệp lạ có `user_version` từ 1 trở lên vẫn được mở | đo được: `sqlite_store.py:145-157,186-190`; hai reviewer cùng tái hiện: `user_version=7` bị từ chối nhưng journal `delete` thành `wal` | `PYTHONPATH=src python3 -m unittest tests.test_store_contract` | Hai reviewer độc lập cùng thấy (SEC và DATA) |
| AUD-CODE-002 | 🟢 | mở | Hai nháp cùng bản hội thoại đều gửi được, khách nhận hai tin, version không tăng | đo được: reviewer ARCH/CODE; chưa có test cho ca này | | Cần quyết định thiết kế có cho nhiều tin trên một bản hội thoại không |
| AUD-CODE-003 | 🟠 | mở | Chuỗi chứa surrogate lẻ: `InMemoryStore` nhận, `SqliteStore` ném `UnicodeEncodeError`; hai store không cùng contract | đo được: reviewer ARCH/CODE, `domain.py:10-20`, `sqlite_store.py:278,293` | `PYTHONPATH=src python3 -m unittest tests.test_store_contract` | Một reviewer tìm, phiên chính chưa tái hiện lại; Gate là test contract sẽ thêm cho cả hai store |
| AUD-CI-001 | 🟢 | mở | CI không có bước quét bí mật; ruleset chỉ đòi `test (3.11)` và `test (3.13)` | đo được: grep `.github/workflows` | | |
| AUD-DEP-001 | 🟢 | mở | Công cụ dev ghim phiên bản nhưng không có hash; `setuptools>=77` không có trần; Dependabot không đọc phiên bản ghim trong `run:` | đo được: `ci.yml:33,56,61`, `pyproject.toml:2` | | |
| AUD-TEST-001 | 🟢 | mở | `test_repo_hygiene` duyệt cả cây làm việc nên tệp gitignore như `.coverage` làm lệnh kiểm chuẩn đỏ trên máy dev | đo được: 197 test, 1 lỗi `UnicodeDecodeError` tại `.coverage` | `PYTHONPATH=src python3 -m unittest tests.test_repo_hygiene` | Tôi tái hiện lại bằng chính lần chạy coverage ở phiên này |
| AUD-HAR-001 | 🟢 | mở | `ai_attribution` để trống nên guard không chặn commit ghi tên model, trong khi AGENTS.md nói có chặn; mọi commit đều có trailer Co-Authored-By model | đo được: `xt.yaml:88`, `git log` | | Có thể chủ ý theo hướng dẫn attribution của công cụ; cần chủ dự án chọn |
| AUD-HAR-002 | 🟢 | mở | AGENTS.md ghi "chưa có BLUEPRINT.md", thực tế đã có (`profile: library-sdk`, quy mô S) | đo được: `sed -n 1,10p BLUEPRINT.md` | | |
| AUD-HAR-003 | 🟢 | mở | PROGRESS.md cũ so với repo (nhánh, số PR, commit cuối, bước tiếp theo về release-please) | đo được: `git log main`, `gh pr list` | | Cập nhật khi bàn giao |
| AUD-DOC-001 | 🟢 | mở | `SECURITY.md:7` còn ghi bản nháp chưa chứng minh tính năng đã bật, trong khi API trả `true` | đo được: `gh api repos/www-donghanhcungban-org/X-Advisor/private-vulnerability-reporting` → `enabled:true` | | |
| AUD-DOC-002 | 🟢 | mở | `README.md:104` nói lưu bền vững cho `resolve_delivery` chưa triển khai, thực tế SqliteStore lưu `resolution_json` | đo được: `migrations.py:76`, `sqlite_store.py:113-126` | | |
| AUD-CFG-001 | 🟢 | mở | JSON registry cho khóa trùng thì khóa sau thắng; `allowed_tenants` nhận dict | đo được: `models.py:194-210` | | |
| AUD-CFG-002 | 🟢 | chấp nhận | `local_only` dựa vào `execution_location` do người vận hành tự khai | đo được: `models.py:122,137` | | Lựa chọn thiết kế đã ghi ở config mẫu · chủ: chủ dự án · hạn: 2027-03-01 |
| AUD-CODE-004 | 🟢 | mở | Nội dung chỉ có ký tự không hiển thị hoặc chứa NUL vẫn được duyệt và gửi | đo được: `domain.py:10-12` | | |
| AUD-CODE-005 | 🟢 | mở | `expected_conversation_version=True` qua được khi version là 1 | đo được: `workflow.py:93,118,146` | | |
| AUD-CODE-006 | 🟢 | mở | `resolve_delivery(NOT_SENT, provider_message_id=...)` bỏ id mà không báo | đo được: `workflow.py:298-304` | | |
| AUD-CODE-007 | 🟢 | mở | `local_only` chỉ được kiểm lại trong `MockProvider.generate`; Protocol không bắt buộc | suy luận: `workflow.py:76-105`, `providers.py:45-49` | | |
| AUD-CI-002 | 🟢 | mở | CODEOWNERS đòi chủ dự án review nhưng ruleset để `require_code_owner_review:false` | đo được: `.github/CODEOWNERS:1`, `rulesets/main.json:18-22` | | Đang được đỡ bởi `merge_autonomy: L1` |
| AUD-XFEAT-002 | 🟢 | mở | `SqliteStore`, `migrate`, `MigrationError`, `SchemaTooNewError` không có trong `__all__` và `docs/api-report.txt` | đo được: grep | | |
| AUD-DATA-002 | 🟢 | mở | Danh sách trạng thái trong `CHECK` lặp lại enum `DraftState` không có test buộc khớp | đo được: `migrations.py:19`, `domain.py:78` | | |
| AUD-DATA-003 | 🟢 | mở | Kết nối `autocommit=True` bị từ chối kèm thông báo sai | đo được: `migrations.py:127` | | |
| AUD-DATA-004 | 🟢 | mở | `ORDER BY rowid` trên bảng khóa TEXT có thể lệch thứ tự sau VACUUM | suy luận: `sqlite_store.py:325` | | |
| AUD-DATA-005 | 🟢 | mở | Chưa có hướng dẫn sao lưu SQLite chế độ WAL | suy luận: `README.md:100`, `docs/OPERATIONS.md` | | |
| AUD-DOC-003 | 🟢 | mở | `README.md:42` liệt kê database là việc tiếp theo trong khi SqliteStore đã có | suy luận: `README.md:37,42,100` | | |
| AUD-DOC-004 | 🟢 | mở | `docs/autopilot/PLAN.md` viết kill switch mặc định tắt, README viết nút dừng gửi mặc định bật | đo được: `PLAN.md:10,52` | | Mã an toàn; chỉ thuật ngữ ngược |
| AUD-DOC-005 | 🟢 | mở | ADR-0001 có nguồn SQLite STRICT ghi chưa kiểm lại ngày | đo được: `docs/adr/0001-sqlite-sau-store-protocol.md:29` | | |
| AUD-ARCH-001 | 🟢 | mở | Không có test giữ ranh giới import giữa các module | suy luận: grep import | | Ranh giới hiện sạch |
| AUD-HAR-004 | 🟢 | mở | `delivery_phase: harden` trong khi PROGRESS ghi giai đoạn G1 | chưa biết: `xt.yaml:44`, `PROGRESS.md:3` | | |
