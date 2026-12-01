# docs/autopilot/PLAN.md — X-Advisor · lưu trữ bền vững SQLite cho lõi

> Duyệt: D-001 (phiên chính tự duyệt) · Blueprint: BLUEPRINT.md (library-sdk, quy mô S)
> Vấn đề: lõi workflow chỉ nằm trong bộ nhớ, mất dữ liệu và không an toàn giữa nhiều tiến trình; chưa thể làm connector, worker hay pilot.
> Người dùng: lập trình viên X-Advisor (và người vận hành sau này) cần lõi có trạng thái bền vững, kiểm thử được.
> Chỉ số: cùng bộ contract test chạy xanh trên InMemoryStore và SqliteStore; thử crash/đua tiến trình không tạo gửi trùng.
> Không làm: connector/webhook thật, API server, xác thực nhân viên, retention/xóa lan truyền, nhập dữ liệu sản phẩm, gọi AI thật, outbox production. Phần P0 01 (phạm vi nghiệp vụ) cần chủ nghiệp vụ nên không thuộc kế hoạch này.

## Mục tiêu của kế hoạch này
Tách luật workflow khỏi nơi lưu (Store), thêm SqliteStore bằng thư viện chuẩn với schema có phiên bản và migration lên/xuống, giữ nguyên mọi bất biến (duyệt gắn chính xác, takeover, kill switch mặc định tắt, `delivery_unknown`). Đây là một phần của P0 02–03 trong `docs/ROADMAP.md`; tài liệu vẫn nói rõ đây chưa phải outbox production.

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
- [x] `T-004` `SqliteStore`: giao dịch `BEGIN IMMEDIATE`, dedupe sự kiện bằng UNIQUE, kill switch lưu bền và mặc định tắt trên DB mới; chạy lại toàn bộ test workflow trên cả hai store (contract test) (sau: T-003; topo: review; files: src/x_advisor/sqlite_store.py, tests/test_store_contract.py) — Gate: `PYTHONPATH=src python3 -m unittest discover -s tests -p test_store_contract.py`
- [x] `T-005` Đồng thời và crash: hai kết nối đua `send` một draft → sender gọi đúng một lần; crash sau khi ghi `sending` → mở lại vẫn giữ hội thoại; replay sự kiện sau mở lại không nhân đôi; sender không giữ khóa DB khi gọi ra ngoài (sau: T-004; topo: review; exec: deep; files: tests/test_sqlite_concurrency.py, src/x_advisor/workflow.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_sqlite_concurrency`

### Lát 4 — Tài liệu và demo
- [x] `T-006` Demo `--db <tệp>` chạy trên SQLite; cập nhật README/ARCHITECTURE/ROADMAP trung thực về phần đã có và chưa có (sau: T-005; files: src/x_advisor/__main__.py, README.md, docs/) — Gate: `PYTHONPATH=src python3 -m x_advisor demo --db /tmp/xadv-demo.sqlite3 > /dev/null && PYTHONPATH=src python3 -m unittest discover -s tests`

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
