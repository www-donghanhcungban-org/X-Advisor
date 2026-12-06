# Changelog

Định dạng theo [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/). Dự án dùng [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html); các bản `0.y.z` chưa ổn định và API có thể đổi.

## [Unreleased]

### Fixed

* Hàng đợi: job dead-letter của tin chưa ai trả lời (nháp bị từ chối vì cũ sau takeover rồi resume) không còn bị đóng nhầm, để sweep chuyển người (AUD-CODE-069).
* Sửa hai lỗi của lượt rà T-313/T-314: worker mất lease nhưng đã làm xong không để sweep chuyển người hay huỷ nháp lần hai (AUD-CODE-066); `resolve_delivery(NOT_SENT)` bị từ chối khi nháp đã có biên nhận của nhà cung cấp (AUD-CODE-067); `trace_draft` liệt kê `earlier_resolutions` (AUD-CODE-068).
* CI: công cụ dev (ruff, mypy, build và phụ thuộc của chúng) ghim phiên bản kèm hash trong `requirements-dev.txt`, cài bằng `--require-hashes`; `setuptools` có trần `<85` (AUD-DEP-001).
* Giao hàng: kết quả mơ hồ đến muộn sau `NOT_SENT` giữ hội thoại (AUD-CODE-008); `Draft.earlier_resolutions` giữ lịch sử đối soát (AUD-CODE-009); `resolve_delivery(SENT)` giữ mã nhà cung cấp của biên nhận muộn và từ chối mã gõ khác (AUD-CODE-011).
* Hàng đợi: `Pipeline.sweep_dead_jobs` chuyển người hội thoại có tin chết trong dead-letter vì worker chết liên tục (AUD-CODE-054); `Store` thêm `settle_dead_job` (đóng job DEAD thành DONE giữ lỗi, không cần migration), `Advisor` thêm `dead_jobs` và `settle_dead_job`; bên cài `Store` riêng cần thêm một phương thức.
* Workflow: `ingest` giữ thứ tự job theo thứ tự đến của sự kiện kể cả khi có sự kiện lưu bằng `receive` trần (AUD-CODE-044); `DispatchResult.draft` là nháp hiện tại khi người vận hành chốt giao nhận trong lúc gửi (AUD-CODE-045).
* Store: `SqliteStore.add_job` từ chối hội thoại của khách khác như bộ nhớ (AUD-CODE-041); số ngoài miền (quá 2**63-1, revision nhỏ hơn 1) bị từ chối giống nhau ở cả hai store (AUD-CODE-043).
* Validator: chủ đề chuyển người viết dính liền (`hoàntiền`, `thanhtoán`) hoặc dính số (`OTP123`) vẫn khớp; chỉ chữ cái liền kề mới biến cụm từ thành từ khác (AUD-CODE-032).
* Sửa hồi quy do chính các bản sửa trước: ký tự vô hình giữa hai từ vẫn là ranh giới từ (AUD-CODE-057); từ thường và từ chỉ số lượng khớp theo dạng có dấu để không nuốt từ sản phẩm hay chuyển người oan (AUD-CODE-058, 059); số viết dạng khác được gấp NFKC (AUD-CODE-060); cụm từ eval chỉ có dấu câu bị từ chối (AUD-CODE-061); ngắt ngay sau khi hoán đổi lúc khôi phục không đặt lại nhật ký cũ (AUD-CODE-062). `ba` không còn tính là từ chỉ số lượng.
* Eval: so cụm từ không phân biệt dấu, khoảng trắng, dấu câu và ký tự vô hình (AUD-CODE-055); tính chi phí của lần gọi thất bại (AUD-CODE-056). `fold_text` và `squash_text` nằm ở `domain.py`.
* Hàng đợi: worker mất lease không tạo nháp thứ hai (AUD-CODE-051); hết ngân sách có nhãn `budget_exceeded` (AUD-CODE-052); tin hết lượt thử vì mô hình lỗi chuyển người thay vì rơi vào dead-letter (AUD-CODE-053). `Advisor.create_draft` có thêm tham số `only_if_none_pending`.
* Kiến thức: bản sửa đổi cũ không sống lại khi bản mới hơn hết hạn (AUD-CODE-049); nhận nguồn bỏ từ thường và không chọn mục nào khi hai mục hòa điểm, câu trả lời sẽ hỏi lại khách (AUD-CODE-050).
* Validator: từ chủ đề chuyển người không còn bị che bằng chữ toàn phần hay ký tự vô hình (AUD-CODE-046); câu trả lời chạm hoàn tiền, pháp lý, thanh toán thì chuyển người (AUD-CODE-047); con số hay từ chỉ số lượng không có trong nguồn đã trích thì chuyển người, không chép chữ số vào lý do (AUD-CODE-048).
* Tin khách chứa ký tự điều khiển vô hại (ngắt dòng của Word, form feed) không còn bị bỏ mất (AUD-CODE-039); `requeue_held_outbox` cần `expected_recipient` nên không thả được entry của tenant khác (AUD-CODE-040).
* Lượt rà delta 2026-12-05: khôi phục cơ sở dữ liệu bị ngắt không còn làm mất commit nằm trong log (AUD-CODE-033); sao lưu và khôi phục giữ quyền 0600 (AUD-CODE-035); lỗi xác thực không đẩy bản ghi duyệt khỏi nhật ký (AUD-CODE-034); console duyệt được nháp có mã chứa ký tự không an toàn cho URL (AUD-CODE-036); `OpsLog` chặn thêm tên bí mật (AUD-CODE-037); `demo` không sập trên terminal không hiển thị được tiếng Việt (AUD-CODE-038).
* Duyệt và gửi kiểm lại hiệu lực nguồn tri thức mà nháp trích dẫn (AUD-CODE-026): nháp trích giá cũ bị chặn lúc duyệt (`source_not_current`) và bị huỷ lúc gửi, không còn tới khách sau khi giá đổi. Thêm `SourceGuard`, `Advisor(source_guard=...)`, `Advisor.cancel_stale_drafts()`; `Pipeline` từ chối `Advisor` không có `SourceGuard`.
* Lô audit 🟢: từ chối surrogate lẻ ở biên nhận và sự kiện (CODE-012), ký tự điều khiển và ký tự trống giả (CODE-013); đổi CRLF thành LF để duyệt nháp qua trình duyệt (CODE-015); câu trả lời chạm chủ đề thanh toán chuyển người (CODE-025); `evaluate` chịu được runner trả sai kiểu và tập holdout rỗng (CODE-027); `Operator` nhận generator (CODE-029); `restore_database` không báo lỗi sau khi đã đổi xong, và `OpsLog` phân biệt mã định danh với bí mật (CODE-032); kiểm bảng SQLite chỉ đếm bảng thật (DATA-006); `migrate()` từ chối phiên bản âm (DATA-007); test ghim ranh giới import (ARCH-001).

## [0.2.1](https://github.com/www-donghanhcungban-org/X-Advisor/compare/v0.2.0...v0.2.1) (2026-12-02)

### Changed

* Không đổi mã hay API của thư viện: bản này chỉ đổi quy trình phát hành. `release-please` chạy theo yêu cầu thay vì mỗi lần push vào `main` (D-012), tệp `VERSION` phải khớp `pyproject.toml` và có test kiểm (D-011), README mô tả các bước phát hành.

## [0.2.0](https://github.com/www-donghanhcungban-org/X-Advisor/releases/tag/v0.2.0) (2026-12-01)


### Added

* khởi tạo X-Advisor và kế hoạch phát triển đa mô hình ([#1](https://github.com/www-donghanhcungban-org/X-Advisor/issues/1)) ([815679c](https://github.com/www-donghanhcungban-org/X-Advisor/commit/815679ca8852b6fee8e0f7fc506d633328789c8f))
* lưu trữ SQLite sau Store protocol, cổng ruff và mypy ([#4](https://github.com/www-donghanhcungban-org/X-Advisor/issues/4)) ([d688843](https://github.com/www-donghanhcungban-org/X-Advisor/commit/d688843e30a13aeae87f638a9fcde3977efaf356))


### Fixed

* huỷ nháp còn lại khi một nháp bắt đầu gửi (AUD-CODE-002) ([#16](https://github.com/www-donghanhcungban-org/X-Advisor/issues/16)) ([e3bc75a](https://github.com/www-donghanhcungban-org/X-Advisor/commit/e3bc75a12e64c9cfe0833bd3cf93ce151b39da81))
* lô 🟢 audit (HAR-001/003, DATA-002/003, CODE-010) ([#18](https://github.com/www-donghanhcungban-org/X-Advisor/issues/18)) ([8dd1042](https://github.com/www-donghanhcungban-org/X-Advisor/commit/8dd1042e4f38b438c8efdb467883e848e8b6baa9))
* send tăng version để đóng hẳn AUD-CODE-002 ([#20](https://github.com/www-donghanhcungban-org/X-Advisor/issues/20)) ([add69d1](https://github.com/www-donghanhcungban-org/X-Advisor/commit/add69d19430b85b4486ace967846a60670db9d10))
* siết workflow duyệt và đối soát gửi sau rà soát PR [#1](https://github.com/www-donghanhcungban-org/X-Advisor/issues/1) ([#3](https://github.com/www-donghanhcungban-org/X-Advisor/issues/3)) ([5cf7e19](https://github.com/www-donghanhcungban-org/X-Advisor/commit/5cf7e197d0afe220f5c9f34757f1d5a3f24a481b))
* sửa 5 phát hiện 🟠 và 🟢 gom được từ audit 2026-12-01 ([#14](https://github.com/www-donghanhcungban-org/X-Advisor/issues/14)) ([ec2cada](https://github.com/www-donghanhcungban-org/X-Advisor/commit/ec2cada2351baf919874930ebc15bbfb750d027b))

## [0.2.0-notes] - 2026-12-01

Ghi chú viết tay cho 0.2.0 (đổi chữ ký công khai: `revise_draft` và `resolve_delivery` nhận `expected_recipient` bắt buộc; sau `send`, nháp mới phải viết theo version mới).

### Added
- Nền tảng offline: lõi duyệt và gửi trong bộ nhớ, danh mục deployment, provider giả lập và demo (PR #1).
- `resolve_delivery` có bằng chứng, `Provenance` gắn vào draft, lỗi miền `UnknownConversationError` và `UnknownDraftError` (PR #3).
- `Store` protocol, `InMemoryStore` và `SqliteStore` với schema có phiên bản, migration lên/xuống và giao dịch `BEGIN IMMEDIATE`; `x-advisor demo --db`.
- Cổng ruff và mypy strict; CI ghim SHA cho GitHub Actions.
- Giấy phép MIT (`LICENSE`, `license = "MIT"` trong `pyproject.toml`), nhất quán với X-Templates; ruleset bảo vệ nhánh mặc định dạng mã ở `.github/rulesets/main.json`.

- Workflow theo lịch kiểm EOL của Python và liên kết ngoài (PR #9); release-please mở PR phát hành từ Conventional Commits, chưa publish lên registry nào (D-005).

- `SqliteStore`, `MigrationError` và `SchemaTooNewError` được export ở `x_advisor` và có trong `docs/api-report.txt`; `docs/OPERATIONS.md` có hướng dẫn sao lưu SQLite chế độ WAL bằng API `backup` (AUD-XFEAT-002, AUD-DATA-005).

- CI có job `secrets` quét toàn lịch sử bằng gitleaks ghim phiên bản và SHA256 (đã kiểm khớp), và ruleset dạng mã đòi thêm check `secrets` (AUD-CI-001). Registry JSON từ chối khóa trùng và object dùng làm danh sách `allowed_tenants` hay `allowed_data_classes` (AUD-CFG-001).

### Changed
- `takeover` và `resume` idempotent; không tạo draft khi hội thoại `human_owned`; hủy nháp giữ approval và ghi lý do; định danh từ chối khoảng trắng ngoài.
- Văn bản người nhập (tin của khách, nội dung nháp, bằng chứng đối soát) được chuẩn hóa NFC ở biên trước khi lưu và băm duyệt; định danh kênh vẫn so sánh đúng từng ký tự. Nháp cũ đã duyệt trên nội dung NFD vẫn qua kiểm băm và được gửi nguyên văn; tin khách cũ lưu NFD được đọc lại ở dạng NFC (cùng một chuỗi theo chuẩn Unicode). NFC vẫn đổi một số ký tự tương đương chính tắc (ví dụ U+2126 thành U+03A9).
- `send` ghi kết quả theo compare-and-set để không đè bản đối soát của người vận hành.

### Fixed
- `revise_draft` và `resolve_delivery` nhận thêm `expected_recipient` bắt buộc (đổi chữ ký công khai) và từ chối `recipient_mismatch`, nên người vận hành hội thoại này không sửa được nháp hay nhả trạng thái giữ của hội thoại khác (AUD-SEC-001).
- Biên nhận đến muộn sau khi người vận hành chốt `NOT_SENT` không còn bị mất: nháp chuyển `delivery_unknown` kèm `provider_message_id` và hội thoại tiếp tục bị giữ cho tới khi đối soát lại; các nháp đang chờ của hội thoại đó (kể cả nháp được duyệt trong lúc đang gửi) bị hủy, nên nháp thay thế không gửi theo sau tin đã đi (AUD-CODE-001).
- `SqliteStore` kiểm tệp lạ trước khi đổi bất cứ PRAGMA nào: tệp có `user_version` âm, từ 1 trở lên mà thiếu bất kỳ bảng nào của X-Advisor, hoặc mới hơn bản đã biết, bị từ chối mà không bị chuyển sang WAL (AUD-DATA-001).
- Văn bản mới vào luồng (`receive`, `create_draft`, `revise_draft`) bị từ chối khi chứa surrogate lẻ (hai store trước đây xử lý khác nhau), NUL hoặc chỉ gồm ký tự không hiển thị; luật chặt chỉ áp ở biên ghi nên bản ghi cũ do phiên bản trước lưu vẫn đọc được; `expected_*` không nhận `bool` làm phiên bản; `resolve_delivery(NOT_SENT, provider_message_id=…)` báo lỗi thay vì bỏ id lặng lẽ (AUD-CODE-003, 004, 005, 006).
- `x-advisor --version` đọc phiên bản từ metadata của gói thay vì chuỗi viết cứng, nên PR phát hành của release-please không để lệch số; test changelog chấp nhận heading do release-please sinh (AUD-XFEAT-001).
- sdist không còn chứa thư mục `tests/` (thêm `MANIFEST.in`); CI kiểm nội dung sdist và wheel.
- `PolicyViolation` có tài liệu; mở cơ sở dữ liệu đã ở đúng phiên bản schema không còn chiếm khóa ghi.
- Mở đồng thời một cơ sở dữ liệu SQLite mới từ nhiều tiến trình không còn lỗi `database is locked`; cơ sở dữ liệu lạ bị từ chối thay vì bị ghi đè schema.

### Security
- Nút dừng gửi mặc định bật trên cơ sở dữ liệu mới và được lưu bền.
