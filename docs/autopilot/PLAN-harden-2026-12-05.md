# docs/autopilot/PLAN-harden-2026-12-05.md — X-Advisor · harden từ rà delta `a47d0d7..dde6272`

> Duyệt: phiên chính tự duyệt (ADR-0008, D-018) · Blueprint: BLUEPRINT.md (library-sdk, quy mô S)
> Vấn đề: ba lượt rà độc lập theo lô trên diff tích lũy (lưu trữ và workflow, pipeline và validator, webhook và console và ops) tìm ra một lỗi đỏ mất dữ liệu khi khôi phục và các lỗi cam ở kiểm giá, chủ đề chuyển người, nhận nguồn, hàng đợi, eval, nhật ký. Mỗi phát hiện đã được tái hiện lại bằng lệnh chạy thật trước khi vào kế hoạch.
> Người dùng: người vận hành X-Advisor và lập trình viên lõi, cần lõi đúng trước khi làm connector và pilot.
> Chỉ số: `release-check` hết FAIL `review_debt`; không 🔴 hoặc 🟠 mở trong sổ audit; 537 test hiện có giữ xanh.
> Không làm: connector, API server, xác thực thật, publish lên registry, quyết định nghiệp vụ P0 01, đổi ruleset hay quyền repo.

## Mục tiêu của kế hoạch này
Sửa các phát hiện đã xác minh theo mức, lỗi nào cũng có test tái hiện đỏ trước khi sửa. Lớp lỗi "giá viết lạ" đã qua T-213 và T-214 nên theo D-611 đổi sang danh sách đóng, không vá thêm ca.

## Ngân sách (4 con số)
- Số vòng tối đa: bỏ trống (mặc định `--single-session`)
- Ngân sách: không đặt
- Timeout mỗi lệnh Gate: 300 giây
- Ngày hết hạn: `--hours 8`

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
- Quyền Actions, ruleset, bí mật, publish: người làm (`loop defer`).
- Dữ liệu khách thật, tin gửi thật: ngoài phạm vi.

## Thứ tự & lý do
1. Đợt 1 — mất dữ liệu và vận hành (T-301, T-302): lỗi đỏ duy nhất, và nhật ký audit bị đẩy mất.
2. Đợt 2 — chủ đề chuyển người và giá (T-303): chặn nháp sai tới người duyệt.
3. Đợt 3 — nguồn và hàng đợi (T-304, T-305, T-306).
4. Đợt 4 — kết quả lô lưu trữ và workflow, tài liệu, sổ audit (T-307, T-308).

## Task

### Đợt 1 — mất dữ liệu và vận hành
- [x] `T-301` RA-C1 (🔴) và RA-C3: `restore_database` hoàn lại các tệp `-wal`/`-shm` đã cất khi bị ngắt giữa chừng (mọi `BaseException`), giữ quyền tệp của đích khi đổi, tạo bản sao lưu với quyền 0600; test tái hiện bằng ngắt giả lập (files: src/x_advisor/ops.py, tests/test_review_hardening.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_review_hardening tests.test_ops`
- [x] `T-302` RA-C2, RA-C4, RA-C6, RA-C5: lỗi xác thực không đẩy mất bản ghi duyệt khỏi `OpsLog`; console giải mã đoạn đường dẫn có `%`; danh sách tên bí mật bắt thêm `auth`, `pass`, `pw`, `creds`, `hmac`, `sig`, `dsn`, `webhook_url`; `demo` không sập khi stdout không phải UTF-8 (files: src/x_advisor/ops.py, src/x_advisor/review_console.py, src/x_advisor/__main__.py, tests/test_review_hardening.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_review_hardening tests.test_review_console tests.test_ops tests.test_demo`

### Đợt 2 — chủ đề chuyển người và giá
- [x] `T-303` RA-B3, RA-B4, RA-B5 (D-611, danh sách đóng): gấp văn bản bằng NFKC và bỏ ký tự định dạng trước khi khớp chủ đề; câu trả lời chạm chủ đề hoàn tiền, pháp lý hay thanh toán thì chuyển người; mọi con số hay từ chỉ số lượng trong câu trả lời không nằm nguyên văn trong nguồn đã trích hay giá đã trích thì chuyển người (files: src/x_advisor/domain.py, src/x_advisor/validator.py, src/x_advisor/pipeline.py, tests/test_validator.py, tests/test_review_hardening.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_validator tests.test_pipeline tests.test_review_hardening`

### Đợt 3 — nguồn và hàng đợi
- [x] `T-304` RA-B2, RA-B7: bản sửa đổi cũ không sống lại khi bản mới hơn đã bắt đầu rồi hết hạn (không còn nguồn thì không báo giá); nhận nguồn bỏ từ phổ biến và hòa điểm giữa hai mục thì hỏi lại thay vì chọn FAQ (files: src/x_advisor/knowledge.py, src/x_advisor/pipeline.py, tests/test_knowledge.py, tests/test_pipeline.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_knowledge tests.test_pipeline`
- [x] `T-305` RA-B1, RA-B6: worker mất lease không tạo nháp thứ hai; hết ngân sách có nhãn `budget_exceeded` và tin hết lượt thử thì chuyển người, không bị bỏ rơi (files: src/x_advisor/pipeline.py, src/x_advisor/workflow.py, tests/test_pipeline.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_pipeline tests.test_inbox_queue`
- [x] `T-306` RA-B8: eval so cụm từ không phân biệt dấu, khoảng trắng và dấu câu, và tính chi phí của lần gọi thất bại (files: src/x_advisor/eval.py, src/x_advisor/domain.py, tests/test_eval.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_eval tests.test_audit_green_batch_2`

### Đợt 4 — kết quả còn lại, tài liệu, sổ audit
- [x] `T-307` RA-A1, RA-A2: tin khách có ký tự điều khiển vô hại không bị bỏ mất; `requeue_held_outbox` ràng buộc người nhận. Các mục xanh của lô A (A3–A7) ghi vào sổ là `mở` (files: src/x_advisor/domain.py, src/x_advisor/workflow.py, tests/test_review_hardening.py, tests/test_outbox.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_review_hardening tests.test_outbox`
- [x] `T-309` Hồi quy do chính các bản sửa gây ra (reviewer ở head `a3ecc63`, mỗi mục tự tái hiện): ký tự định dạng vừa che từ vừa là ranh giới từ; từ thường của `STOP_WORDS` và từ chỉ số lượng trùng sau khi bỏ dấu; số viết dạng khác (⑤⓪, ５０, twenty); cụm từ eval toàn dấu câu; ngắt ngay sau khi hoán đổi lúc khôi phục (files: src/x_advisor/domain.py, src/x_advisor/validator.py, src/x_advisor/pipeline.py, src/x_advisor/eval.py, src/x_advisor/ops.py, tests/test_validator.py, tests/test_pipeline.py, tests/test_eval.py, tests/test_review_hardening.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_validator tests.test_pipeline tests.test_eval tests.test_review_hardening`
- [x] `T-308` Ghi toàn bộ phát hiện vào `docs/ops/AUDIT-STATUS.md` với PR, cập nhật SHA quét, CHANGELOG, PROGRESS và `docs/api-report.txt` nếu bề mặt đổi (files: docs/ops/AUDIT-STATUS.md, CHANGELOG.md, PROGRESS.md) — Gate: `python3 .xtemplates/scripts/xt.py audit check --strict docs/ops/AUDIT-STATUS.md`
- [x] `T-310` Nợ 🟢 đợt A (AUD-CODE-032 phần còn lại): chủ đề chuyển người viết dính liền hoặc dính số vẫn khớp (files: src/x_advisor/validator.py, tests/test_validator.py) — Gate: `PYTHONPATH=src python3 -m unittest tests.test_validator`
- [x] `T-311` Nợ 🟢 đợt B (AUD-CODE-041, 043; ghi 042, 007 chấp nhận và DATA-004 bác bỏ): hai store trả lời giống nhau cho đầu vào sai (files: src/x_advisor/jobs.py, src/x_advisor/store.py, src/x_advisor/sqlite_store.py, tests/test_review_hardening.py) — Gate: `PYTHONPATH=src python3 -m unittest discover -s tests`
- [x] `T-312` Nợ 🟢 đợt C (AUD-CODE-044, 045): job theo thứ tự đến của sự kiện; kết quả gửi mang nháp hiện tại (files: src/x_advisor/workflow.py, tests/test_review_hardening.py, tests/test_outbox.py) — Gate: `PYTHONPATH=src python3 -m unittest discover -s tests`
- [x] `T-313` Nợ 🟢 đợt D (AUD-CODE-054): quét dead-letter chuyển người, `Store.settle_dead_job` đóng job DEAD (files: src/x_advisor/store.py, src/x_advisor/sqlite_store.py, src/x_advisor/workflow.py, src/x_advisor/pipeline.py, tests/test_pipeline.py, tests/test_review_hardening.py, docs/api-report.txt) — Gate: `PYTHONPATH=src python3 -m unittest discover -s tests`
- [x] `T-314` Nợ 🟢 đợt E (AUD-CODE-008, 009, 011; ghi 028 và 016 chấp nhận): biên nhận muộn giữ hội thoại, giữ lịch sử đối soát và mã nhà cung cấp thật (files: src/x_advisor/domain.py, src/x_advisor/workflow.py, src/x_advisor/sqlite_store.py, tests/test_review_hardening.py, docs/api-report.txt) — Gate: `PYTHONPATH=src python3 -m unittest discover -s tests`
- [x] `T-316` Sửa hai lỗi cam và một nợ xanh từ lượt rà T-313/T-314 (AUD-CODE-066, 067, 068): sweep không xử lý lại tin đã xử lý, NOT_SENT không đè biên nhận, trace có lịch sử (files: src/x_advisor/pipeline.py, src/x_advisor/workflow.py, src/x_advisor/ops.py, tests/test_pipeline.py, tests/test_review_hardening.py, docs/api-report.txt) — Gate: `PYTHONPATH=src python3 -m unittest discover -s tests`
- [x] `T-315` Nợ 🟢 đợt F (AUD-DEP-001; ghi CI-002 chấp nhận, CODE-029 đã sửa): công cụ dev ghim hash, trần setuptools (files: requirements-dev.txt, .github/workflows/ci.yml, .github/dependabot.yml, pyproject.toml, tests/test_ci_config.py) — Gate: `PYTHONPATH=src python3 -m unittest discover -s tests`
- [x] `T-317` Siết test canh `pip install` trong CI (nợ của lượt rà T-315): bắt `pip3`, nhiều dấu cách, `pipx`, `uv`, lệnh nối dòng và gói ghim hai lần (files: tests/test_ci_config.py) — Gate: `PYTHONPATH=src python3 -m unittest discover -s tests`
- [x] `T-318` Sửa lỗi cam của lượt rà bản sửa T-316 (AUD-CODE-069): chỉ đóng job DEAD khi tin đã được xử lý (files: src/x_advisor/pipeline.py, tests/test_pipeline.py) — Gate: `PYTHONPATH=src python3 -m unittest discover -s tests`
