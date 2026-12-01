# docs/autopilot/PLAN-harden-2026-12-01.md — X-Advisor · harden từ sổ audit

> Duyệt: phiên chính tự duyệt (ADR-0008, ghi D-006) · Blueprint: BLUEPRINT.md (library-sdk, quy mô S)
> Vấn đề: audit 2026-12-01 còn 5 🟠 mở, hai lỗi nằm ở luồng gửi và duyệt (mất biên nhận khi chốt NOT_SENT lúc đang gửi; sửa nháp và nhả giữ không ràng người nhận). Đường phát hành chưa chạy.
> Người dùng: người vận hành X-Advisor sau này và lập trình viên lõi, cần luồng duyệt và gửi đúng trước khi làm connector.
> Chỉ số: `audit check docs/ops/AUDIT-STATUS.md --strict` exit 0 (không 🔴/🟠 mở); `release-check` không còn FAIL do audit hoặc verify.
> Không làm: connector, API server, xác thực, publish lên registry, quyết định nghiệp vụ P0 01, thay đổi ruleset hay quyền repo.

## Mục tiêu của kế hoạch này
Sửa các phát hiện đã xác minh theo mức, bug nào cũng có test tái hiện đỏ trước, rồi tới cổng ký. Lát nào thay đổi hành vi lõi dùng chung bộ contract test cho cả InMemoryStore và SqliteStore.

## Ngân sách (4 con số)
- Số vòng tối đa: bỏ trống (mặc định `--single-session`)
- Ngân sách: không đặt
- Timeout mỗi lệnh Gate: 300 giây
- Ngày hết hạn: `--hours 6`

## Hạn
| Loại | Ngày | Hậu quả nếu trễ | Cách xử lý khi trễ |
|---|---|---|---|
| Hạn thật | (không có) | — | — |
| Hạn mong muốn | 2026-12-08 | nội bộ | cắt đợt 4, không hạ cổng |

## Ủy quyền production
- grant: payments | mode=sandbox | max_per_txn=0 | refund=false
- grant: data_delete | hard_delete=false | max_rows=100
- grant: data_export | pii=false | max_rows=10000
- grant: outbound_messages | live=false | max_per_hour=0
- grant: auth_crypto | custom_crypto=false
- grant: secrets | read_values=false

## Điểm dừng bắt buộc về hành động
- Quyền Actions tạo PR, ruleset, bí mật, publish: người làm (`loop defer`).
- Dữ liệu khách thật, tin gửi thật: ngoài phạm vi.

## Thứ tự & lý do
1. Đợt 1 — luồng gửi và duyệt (T-101, T-102): lỗi gây gửi trùng hoặc đổi nháp sai chỗ, lõi của sản phẩm.
2. Đợt 2 — lưu trữ (T-103, T-104): DB lạ bị đổi, hai store lệch contract.
3. Đợt 3 — phát hành và test vệ sinh (T-105, T-106): mở đường cho PR phát hành, bỏ đỏ giả cục bộ.
4. Đợt 4 — tài liệu, harness, CI (T-107, T-108).

## Task

### Đợt 1 — luồng gửi và duyệt
- [ ] `T-101` AUD-SEC-001: `revise_draft` và `resolve_delivery` nhận `expected_recipient` bắt buộc, so với `draft.key` như `approve`; cập nhật demo, README và test cũ; thêm test chéo tenant chạy trên cả hai store (files: src/x_advisor/workflow.py, src/x_advisor/__main__.py, tests/test_hardening.py, tests/test_store_contract.py, tests/test_workflow.py, README.md, docs/api-report.txt) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_hardening tests.test_store_contract tests.test_workflow`
- [ ] `T-102` AUD-CODE-001: khi chốt NOT_SENT trong lúc đang gửi mà sender sau đó trả biên nhận thành công thì lưu biên nhận muộn vào bản ghi nháp và giữ hội thoại ở trạng thái giữ cho tới khi người vận hành xác nhận lại; cập nhật docstring và test `test_hardening.py:158` kiểm biên nhận, giữ và lần gửi kế (files: src/x_advisor/workflow.py, src/x_advisor/domain.py, src/x_advisor/store.py, src/x_advisor/sqlite_store.py, src/x_advisor/migrations.py, tests/test_hardening.py, tests/test_migrations.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_hardening tests.test_store_contract tests.test_migrations`

### Đợt 2 — lưu trữ
- [ ] `T-103` AUD-DATA-001: kiểm `user_version` và schema trước khi bật WAL, từ chối DB lạ có `user_version` từ 1 trở lên không phải của X-Advisor; test cho ca 0, 1 và 7 (files: src/x_advisor/sqlite_store.py, tests/test_store_contract.py, CHANGELOG.md) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_store_contract tests.test_migrations`
- [ ] `T-104` AUD-CODE-003 và AUD-CODE-004/005/006: từ chối chuỗi không mã hóa UTF-8 được, nội dung chỉ có ký tự định dạng hoặc NUL, `bool` làm phiên bản, và `provider_message_id` đi kèm NOT_SENT; test contract cho cả hai store (files: src/x_advisor/domain.py, src/x_advisor/workflow.py, src/x_advisor/store.py, tests/test_store_contract.py, tests/test_hardening.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_store_contract tests.test_hardening tests.test_unicode`

### Đợt 3 — phát hành và test vệ sinh
- [ ] `T-105` AUD-XFEAT-001 phần sửa được: `--version` đọc từ metadata của gói, test changelog chịu được heading phiên bản do release-please sinh, thêm test `--version` khớp pyproject; phần quyền Actions để `loop defer` (files: src/x_advisor/__main__.py, tests/test_repo_hygiene.py, tests/test_release_config.py, release-please-config.json) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_release_config tests.test_repo_hygiene tests.test_public_api`
- [ ] `T-106` AUD-TEST-001: `test_repo_hygiene` liệt kê tệp bằng `git ls-files` (không đọc tệp gitignore); thêm test tái hiện bằng tệp tạm ngoài danh sách (files: tests/test_repo_hygiene.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_repo_hygiene`

### Đợt 4 — tài liệu, harness, CI
- [ ] `T-107` Tài liệu và harness lệch mã: AUD-DOC-001/002/003/004/005, AUD-HAR-002/004, AUD-XFEAT-002 (`__all__` và api-report cho SqliteStore), AUD-DATA-005 (hướng dẫn sao lưu SQLite WAL) (files: SECURITY.md, README.md, AGENTS.md, docs/autopilot/PLAN.md, docs/adr/0001-sqlite-sau-store-protocol.md, docs/OPERATIONS.md, src/x_advisor/__init__.py, docs/api-report.txt) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_public_api tests.test_repo_hygiene && python3 .xtemplates/scripts/check-links.py`
- [ ] `T-108` AUD-CI-001: job gitleaks toàn lịch sử ở CI (binary ghim phiên bản và SHA256) và AUD-CFG-001 (từ chối khóa JSON trùng, bắt buộc kiểu list) (files: .github/workflows/ci.yml, src/x_advisor/models.py, tests/test_ci_config.py, tests/test_providers.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_ci_config tests.test_providers`
