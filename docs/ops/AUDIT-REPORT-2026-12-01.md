# AUDIT-REPORT — X-Advisor · 2026-12-01

> Commit: `9d6854e53601cd2737f5c386f095ab32257ae282` (nhánh quét thêm hai tệp phản hồi khung, không đổi mã) · Phạm vi: toàn bộ · Người quét: ba reviewer (Opus 5.5, high) chia cụm SEC/CFG/DEP/CI, ARCH/CODE/TEST, DOC/HAR/XFEAT/DATA · Xác minh đối kháng: reviewer-alt khác ba người tìm
> `xt.py audit check docs/ops/AUDIT-STATUS.md` → exit 0

## 1. Tóm tắt
| Mức | Mở | Đã sửa | Chấp nhận | Bác bỏ |
|---|---|---|---|---|
| 🔴 | 0 | 0 | 0 | 0 |
| 🟠 | 5 | 0 | 0 | 0 |
| 🟢 | 25 | 0 | 1 | 0 |

Kết luận: không có 🔴, nhưng 5 🟠 mở thì `release-check` vẫn phải NO-GO cho tới khi sửa; hai lỗi quan trọng nhất đều nằm ở luồng gửi và duyệt, là lõi của sản phẩm.

## 2. Phạm vi và tín hiệu
`audit plan`: 111 file, Python 32, shell 12, test 16, không UI, CI 3 workflow. A11Y N/A; PERF rút gọn (chỉ đo thời gian suite và demo). DATA bị `plan` đánh N/A vì không có file SQL, nhưng repo có `SqliteStore` và `migrations.py`, nên đã quét: ghi nhận là lỗi dò của công cụ plan. Công cụ thiếu (kết quả nhóm tương ứng là `chưa biết`): lint-imports, semgrep, osv-scanner, bandit, vulture, jscpd, pytest, k6, actionlint, zizmor, lychee, pip-audit.

## 3. Lệnh đã chạy
| Nhóm | Lệnh | Exit | Kết quả chính |
|---|---|---|---|
| SEC | `gitleaks detect --source . --no-banner` | 0 | 42 commit, không rò rỉ |
| TEST | `coverage run --branch -m unittest discover -s tests` | 0 | 192 test OK, coverage 96% |
| TEST | `unittest discover` trong cây có `.coverage` | 1 | 197 test, 1 lỗi `UnicodeDecodeError` ở `test_repo_hygiene` (AUD-TEST-001) |
| HAR | `xt.py doctor --fix` | 2 | 0 lỗi, 1 cảnh báo sandbox |
| Blueprint | `blueprint-status --strict` | 0 | MUST 50 đạt, 22 miễn, 0 chưa |
| Phát hành | `xt.py release-check` | NO-GO | thiếu sổ audit (nay đã có) và chưa `loop verify --all` |
| ARCH/CODE | mutation tắt 4 chốt trên bản sao | | cả 4 có test đỏ |

## 4. Phát hiện chi tiết (🟠)
### AUD-SEC-001 🟠 `revise_draft` và `resolve_delivery` không ràng người nhận
- **Bằng chứng:** đo được, `workflow.py:107-123,264-287`.
- **Tái hiện:** 1. Tạo nháp của tenant-b, gửi gặp `DeliveryUncertainError` (hội thoại bị giữ). 2. Gọi `revise_draft(id, "noi dung khac")` không kèm người nhận: nội dung đổi, phê duyệt mất. 3. Gọi `resolve_delivery(id, NOT_SENT, operator_id="op-of-tenant-a")`: nháp thành `failed`, giữ được nhả. → trái yêu cầu ràng danh tính người nhận ở AGENTS.md §9. `send` với người nhận sai thì bị `recipient_mismatch`.
- **Xác minh đối kháng:** tái hiện được, reviewer-alt, claude-opus-5-5, effort high, trên InMemoryStore và SqliteStore.
- **Giới hạn:** lõi chưa có danh tính người gọi, nên đây là thiếu ràng chống nhầm chứ chưa phải vượt quyền xác thực.
- **Sửa:** thêm `expected_recipient` bắt buộc cho hai hàm, so với `draft.key`; test chéo tenant cho cả hai store.

### AUD-CODE-001 🟠 Mất biên nhận khi chốt `NOT_SENT` đúng lúc đang gửi
- **Bằng chứng:** đo được, `workflow.py:255-261,286`.
- **Tái hiện:** 1. Nháp đã duyệt, sender đang chạy. 2. Người vận hành gọi `resolve_delivery(NOT_SENT)` (SqliteStore: kết nối thứ hai). 3. Sender trả `SendReceipt("prov-REAL-1")`. → `PolicyViolation('delivery_resolved_during_send')` chỉ có `reason`; nháp ở `failed/confirmed_not_sent`, id nhà cung cấp không được lưu, hội thoại nhả giữ, nháp thứ hai gửi tiếp được và khách nhận hai tin.
- **Xác minh đối kháng:** tái hiện được, cùng reviewer-alt, hai store cho kết quả giống hệt.
- **Gốc:** `resolve_delivery` chấp nhận `SENDING` mà lõi không có lease hay mốc thời gian để phân biệt đang gửi thật với chết giữa chừng. Test `test_hardening.py:158` đang khóa hành vi này.
- **Sửa:** lưu biên nhận muộn vào bản ghi nháp và giữ hội thoại ở trạng thái giữ cho tới khi người vận hành xác nhận; thêm test kiểm biên nhận, nhả giữ và lần gửi sau.

### AUD-XFEAT-001 🟠 Đường phát hành hỏng
- **Bằng chứng:** đo được. `gh api …/actions/permissions/workflow` → `can_approve_pull_request_reviews:false`; lần chạy release-please 46635376947 báo `GitHub Actions is not permitted to create or approve pull requests`; nhánh `release-please--branches--main--components--x-advisor` tồn tại trên remote không kèm PR; reviewer đo thêm: bản trên nhánh đó đề xuất 0.2.0, chèn lên trên `[Unreleased]` và làm test changelog đỏ, `--version` vẫn in `0.1.0.dev0`.
- **Xác minh:** phiên chính kiểm trực tiếp phần quyền Actions và nhánh; phần test changelog và `--version` do reviewer đo (chưa chạy lại).
- **Sửa:** `--version` đọc `importlib.metadata`; chỉnh test changelog chịu được heading phiên bản do release-please sinh; khai `extra-files` nếu cần. Phần quyền Actions: `loop defer` cho chủ repo.

### AUD-DATA-001 🟠 WAL bật trước khi kiểm schema
- **Bằng chứng:** đo được bởi hai reviewer độc lập. DB lạ có `user_version=7` bị từ chối nhưng journal đã từ `delete` sang `wal`; DB lạ có `user_version=1` vẫn mở được rồi lỗi ở truy vấn đầu.
- **Sửa:** kiểm `user_version` và schema trước `_enable_wal`; test contract.

### AUD-CODE-003 🟠 Hai store lệch contract với chuỗi không mã hóa UTF-8 được
- **Bằng chứng:** đo được bởi một reviewer (chưa tái hiện lại ở phiên chính): `InboundEvent` hoặc nội dung nháp chứa surrogate lẻ được `InMemoryStore` nhận, `SqliteStore` ném `UnicodeEncodeError`.
- **Sửa:** từ chối chuỗi không mã hóa UTF-8 được ngay ở biên; thêm vào bộ test contract.

## 5. Kế hoạch sửa theo đợt
1. **Đợt 1 (🟠 luồng gửi):** AUD-SEC-001 và AUD-CODE-001, một PR, test đỏ trước.
2. **Đợt 2 (🟠 lưu trữ):** AUD-DATA-001 và AUD-CODE-003, một PR.
3. **Đợt 3 (phát hành):** AUD-XFEAT-001 phần sửa được; phần quyền Actions `loop defer`.
4. **Đợt 4 (🟢 gom được):** AUD-TEST-001, AUD-HAR-002/003, AUD-DOC-001/002/003, AUD-CODE-004/005/006, AUD-CFG-001, AUD-XFEAT-002, AUD-CI-001.
5. **Nợ có chủ:** AUD-CODE-002 cần quyết định thiết kế (nhiều tin trên một bản hội thoại), AUD-HAR-001 cần chủ dự án chọn `ai_attribution`; các 🟢 còn lại giữ làm nợ.

## 6. Chưa biết
Bí mật trong lịch sử (đã đo lại bằng phiên chính, sạch); công cụ thiếu ở §2; luồng đua nhiều tiến trình và lùi migration nhiều bước mới chỉ được đọc mã; ruleset đã xác nhận qua API ở phiên này.
