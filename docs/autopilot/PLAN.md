# docs/autopilot/PLAN.md — X-Advisor · lưu trữ bền vững SQLite cho lõi

> Duyệt: D-001 (phiên chính tự duyệt) · Blueprint: BLUEPRINT.md (library-sdk, quy mô S)
> Vấn đề: lõi workflow chỉ nằm trong bộ nhớ, mất dữ liệu và không an toàn giữa nhiều tiến trình; chưa thể làm connector, worker hay pilot.
> Người dùng: lập trình viên X-Advisor (và người vận hành sau này) cần lõi có trạng thái bền vững, kiểm thử được.
> Chỉ số: cùng bộ contract test chạy xanh trên InMemoryStore và SqliteStore; thử crash/đua tiến trình không tạo gửi trùng.
> Không làm: connector/webhook thật, API server, xác thực nhân viên, retention/xóa lan truyền, nhập dữ liệu sản phẩm, gọi AI thật, outbox production. Phần P0 01 (phạm vi nghiệp vụ) cần chủ nghiệp vụ nên không thuộc kế hoạch này.

## Mục tiêu của kế hoạch này
Tách luật workflow khỏi nơi lưu (Store), thêm SqliteStore bằng thư viện chuẩn với schema có phiên bản và migration lên/xuống, giữ nguyên mọi bất biến (duyệt gắn chính xác, takeover, công tắc dừng gửi mặc định bật (gửi bị dừng), `delivery_unknown`). Đây là một phần của P0 02–03 trong `docs/ROADMAP.md`; tài liệu vẫn nói rõ đây chưa phải outbox production.

## Ngân sách (4 con số)
- Số vòng tối đa: bỏ trống (mặc định `--single-session`)
- Ngân sách: không đặt
- Timeout mỗi lệnh Gate: 300 giây
- Ngày hết hạn: `--hours 6`

## Hạn
| Loại | Ngày | Hậu quả nếu trễ | Cách xử lý khi trễ |
|---|---|---|---|
| Hạn thật | (không có) | — | — |
| Hạn mong muốn | 2026-12-08 | nội bộ | cắt T-006 phần CLI, không hạ cổng |

## Ủy quyền production
- grant: payments | mode=sandbox | max_per_txn=0 | refund=false
- grant: data_delete | hard_delete=false | max_rows=100
- grant: data_export | pii=false | max_rows=10000
- grant: outbound_messages | live=false | max_per_hour=0
- grant: auth_crypto | custom_crypto=false
- grant: secrets | read_values=false

## Điểm dừng bắt buộc về hành động
- Dữ liệu khách thật, tin gửi thật, tài khoản kênh/AI thật: ngoài phạm vi, `loop defer` nếu gặp.
- Đổi trạng thái repo (visibility), merge PR ngoại lệ cứng: người làm.

## Thứ tự & lý do
1. Lát 1 — Công cụ cổng (T-001): lint/typecheck trước để mọi lát sau bị kiểm.
2. Lát 2 — Tách Store (T-002): refactor không đổi hành vi, rủi ro thấp, mở đường.
3. Lát 3 — SQLite (T-003…T-005): schema/migration, store, thử đồng thời và crash — phần rủi ro cao nhất, có review độc lập.
4. Lát 4 — Tài liệu và demo (T-006).

## Task

### Lát 1 — Công cụ cổng
- [x] `T-001` Cấu hình ruff + mypy (strict vừa phải) trong pyproject, điền `lint`/`typecheck` ở xt.yaml, thêm bước CI; sửa mọi lỗi hiện có không đổi hành vi (files: pyproject.toml, xt.yaml, .github/workflows/ci.yml, src/, tests/) — Gate: `ruff check src tests && python3 -m mypy src`

### Lát 2 — Tách Store
- [x] `T-002` Tách luật khỏi nơi lưu: `Store` protocol + `InMemoryStore`, `Advisor(store)` giữ API cũ, `InMemoryAdvisor` là Advisor(InMemoryStore); 53 test cũ xanh nguyên văn (sau: T-001; files: src/x_advisor/workflow.py, src/x_advisor/store.py, tests/) — Gate: `PYTHONPATH=src python3 -m unittest discover -s tests`

### Lát 3 — SQLite
- [x] `T-003` Schema versioned + migration lên/xuống (`migrations.py`): từ chối DB có phiên bản mới hơn mã, foreign_keys bật, ca biên: DB rỗng, chạy lại lũy đẳng, xuống bản 0 (sau: T-002; files: src/x_advisor/migrations.py, tests/test_migrations.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_migrations`
- [x] `T-004` `SqliteStore`: giao dịch `BEGIN IMMEDIATE`, dedupe sự kiện bằng UNIQUE, công tắc dừng gửi lưu bền và mặc định bật (gửi bị dừng) trên DB mới; chạy lại toàn bộ test workflow trên cả hai store (contract test) (sau: T-003; topo: review; files: src/x_advisor/sqlite_store.py, tests/test_store_contract.py) — Gate: `PYTHONPATH=src python3 -m unittest discover -s tests -p test_store_contract.py`
- [x] `T-005` Đồng thời và crash: hai kết nối đua `send` một draft → sender gọi đúng một lần; crash sau khi ghi `sending` → mở lại vẫn giữ hội thoại; replay sự kiện sau mở lại không nhân đôi; sender không giữ khóa DB khi gọi ra ngoài (sau: T-004; topo: review; exec: deep; files: tests/test_sqlite_concurrency.py, src/x_advisor/workflow.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_sqlite_concurrency`

### Lát 4 — Tài liệu và demo
- [x] `T-006` Demo `--db <tệp>` chạy trên SQLite; cập nhật README/ARCHITECTURE/ROADMAP trung thực về phần đã có và chưa có (sau: T-005; files: src/x_advisor/__main__.py, README.md, docs/) — Gate: `PYTHONPATH=src python3 -m x_advisor demo --db /tmp/xadv-demo.sqlite3 > /dev/null && PYTHONPATH=src python3 -m unittest discover -s tests`

### Đợt 2 (D-003) — sàn MUST của blueprint library-sdk
> Mở rộng PLAN theo yêu cầu của Stop hook: làm thật mục làm được, `[~]` có điều kiện thật cho mục không áp dụng, `loop defer` cho mục cần chủ dự án (license, ruleset, vulnerability reporting, publish). Không tick không bằng chứng; không thêm phụ thuộc runtime; hành vi nghiệp vụ chỉ đổi ở T-010 (chuẩn hóa NFC).

### Lát 5 — Tệp vệ sinh và đóng gói
- [x] `T-007` Thêm `.gitattributes`, `.editorconfig` (utf-8), `CHANGELOG.md` (Unreleased), `CODEOWNERS` cho đường dẫn cổng/CI/hook, `.github/dependabot.yml` (pip, github-actions), `SECURITY.md` (bản nháp trỏ báo lỗi riêng tư của GitHub, chưa có địa chỉ email), `.python-version`, mục "Phụ thuộc mới" trong PR template, `py.typed` và cấu hình gói; test kiểm sự tồn tại và nội dung (sau: T-006; files: .gitattributes, .editorconfig, CHANGELOG.md, .github/, SECURITY.md, .python-version, pyproject.toml, src/x_advisor/py.typed, tests/test_repo_hygiene.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_repo_hygiene`

### Lát 6 — CI và format
- [x] `T-008` Áp dụng `ruff format`, điền `format`/`format_check` ở xt.yaml, thêm vào CI: format --check, kiểm commit theo Conventional Commits, kiểm CHANGELOG, kiểm liên kết nội bộ, readme-smoke (chạy lệnh cài/chạy/test của README); thêm kiểm tra tĩnh `tests/test_ci_config.py` (sau: T-007; files: .github/workflows/ci.yml, xt.yaml, tests/test_ci_config.py, src/, tests/) — Gate: `ruff format --check src tests && PYTHONPATH=src python3 -m unittest tests.test_ci_config`

### Lát 7 — Lint nghiêm
- [x] `T-009` Bật thêm rule ruff `S` (bandit) và `BLE`; mọi `noqa` và rule tắt có lý do tại chỗ; test kiểm không có `noqa` thiếu lý do và không có `except: pass`; không đổi hành vi (sau: T-008; files: pyproject.toml, src/, tests/test_lint_policy.py) — Gate: `ruff check src tests && python3 -m mypy src && PYTHONPATH=src python3 -m unittest tests.test_lint_policy`

### Lát 8 — Chuẩn hóa NFC
- [x] `T-010` Chuẩn hóa NFC ở biên trước khi lưu: `InboundEvent.text` và nội dung draft (tạo/sửa) trước khi băm; ca biên: NFD và NFC cùng một chuỗi, replay NFD của sự kiện đã lưu NFC là trùng, chuỗi rỗng sau chuẩn hóa vẫn bị từ chối, hash duyệt theo nội dung đã chuẩn hóa (sau: T-009; topo: review; files: src/x_advisor/domain.py, src/x_advisor/workflow.py, tests/test_unicode.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_unicode`

### Lát 9 — Kiểm thử biên và giao diện công khai
- [x] `T-011` Test biên null/0/rỗng cho trường tuỳ chọn, timeout tường minh khi DB bị khóa, import không side effect, API report `docs/api-report.txt` khớp `__all__`, nội dung sdist/wheel không có test/secret, thời gian UTC trong schema (sau: T-010; files: tests/test_boundaries.py, tests/test_public_api.py, docs/api-report.txt) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_boundaries tests.test_public_api`

### Lát 10 — Đối chiếu blueprint
- [x] `T-012` Tick/miễn/hoãn từng mục MUST bằng script có bảng ánh xạ: mục đạt có `— Kiểm:` chạy lại được, mục không áp dụng nêu điều kiện, mục cần người đã `loop defer`; chạy `blueprint-status --run`: mọi lệnh Kiểm của mục đã tick phải xanh. `--strict` còn đỏ có chủ đích cho tới khi chủ dự án xử lý 10 mục đã `loop defer` (sau: T-011; files: BLUEPRINT.md, docs/autopilot/) — Gate: `python3 .xtemplates/scripts/xt.py blueprint-status BLUEPRINT.md --run`

## Phụ thuộc ngoài
| Việc | Bên ngoài | Ngày cam kết | Kế hoạch B |
|---|---|---|---|
| ruff, mypy | PyPI (dev-only, không vào runtime) | — | chỉ chạy ở CI/dev; nếu không cài được thì `python3 -m compileall` |

## Ước lượng
| Task | P50 | P90 |
|---|---|---|
| T-001 | 0,25 ngày | 0,5 ngày |
| T-002 | 0,5 ngày | 1 ngày |
| T-003 | 0,5 ngày | 1 ngày |
| T-004 | 1 ngày | 2 ngày |
| T-005 | 1 ngày | 2 ngày |
| T-006 | 0,25 ngày | 0,5 ngày |
Tổng: P50 ~3,5 ngày · P85 ~6 ngày
