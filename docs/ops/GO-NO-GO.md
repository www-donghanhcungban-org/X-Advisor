# GO/NO-GO — X-Advisor · phát hành v0.2.0 · 2026-12-02

> Commit: `f6efa73bf332` · Blueprint: `xt.py blueprint-status BLUEPRINT.md --strict --run` → exit 0 (MUST mở: 0, lệnh kiểm đỏ: 0, MUST tick không có lệnh kiểm: 0) · CI: PR #33 xanh (`secrets`, `test (3.11)`, `test (3.13)`)
> Người kiểm: agent phiên chính (report-only) và các reviewer-alt độc lập · Phạm vi: thư viện Python chạy offline (lõi tham chiếu); không có dịch vụ chạy liên tục, UI hay deploy production.

subject: content b8139046be3c23f1f342b8cb184fed4bc318183f284d155d98133c05879059e1

## 1. Đếm
| Mức | PASS | FAIL | N/A |
|---|---|---|---|
| BLOCKER | 7 | 0 | 6 |
| SHOULD | 1 | 0 | 6 |
| NICE | 0 | 0 | 0 |

Phần máy: `xt.py release-check` → mọi hàng BLOCKER PASS (`blueprint`, `audit`, `verify`, `tree`, `prod_switch`, `phase`, `review_debt`); hàng `go_no_go` chờ chữ ký §5.

## 2. Danh mục kiểm
| # | Mức | Mục | Máy đã chạy: kết quả | Nhãn bằng chứng | Máy đã chạy: bằng chứng | Người đã đọc (tên · ngày) |
|---|---|---|---|---|---|---|
| 1 | BLOCKER | Build tái lập, không lỗi lint/type, không cờ giấu lỗi | PASS | real-path | `dev-task.sh gate-fast` xanh; CI `test (3.11)` và `test (3.13)` pass | |
| 2 | BLOCKER | Toàn bộ test xanh | PASS | real-path | `PYTHONPATH=src python3 -m unittest discover -s tests` → 228 test OK; `loop verify --all` XANH (5 Gate, 50 lệnh kiểm) | |
| 3 | BLOCKER | Blueprint: 0 MUST mở | PASS | real-path | `blueprint-status --strict` exit 0 (50 đạt, 22 `[~] Không áp dụng` có điều kiện xét lại) | |
| 4 | BLOCKER | Không secret trong repo và lịch sử git | PASS | real-path | CI job `secrets` (gitleaks 8.30.1, toàn lịch sử) pass trên PR #33 | |
| 5 | BLOCKER | Phụ thuộc: 0 lỗ hổng cao; license trong allowlist | PASS | asserted-not-measured | Runtime không có phụ thuộc ngoài thư viện chuẩn; `pip-audit` và `osv-scanner` chưa chạy (AUD-DEP-001 🟢 mở) | |
| 6 | BLOCKER | Kiểm quyền phía server cho thao tác nhạy cảm | N/A | — | Thư viện, không có server; ràng buộc người nhận/tenant do `Advisor` kiểm, test `test_hardening.py` | |
| 7 | BLOCKER | Threat model mức Cao có biện pháp | N/A | — | Chưa có `THREAT-MODEL.md`; quy mô S, rà bảo mật bằng audit nhóm SEC (0 🔴/🟠 mở) | |
| 8 | BLOCKER | Migration có đường lùi; rollback đã diễn tập | N/A | — | Migration SQLite có hướng xuống (`migrate(target=…)`, test `test_migrations.py`); chưa có deploy để diễn tập | |
| 9 | BLOCKER | Backup bật và khôi phục thử | N/A | — | `SqliteStore` chỉ là kho tham chiếu, chưa có backup đã diễn tập (nợ chấp nhận, hạn trước pilot gửi thật) | |
| 10 | BLOCKER | Giám sát và cảnh báo | N/A | — | Không có dịch vụ chạy | |
| 11 | BLOCKER | Dữ liệu cá nhân: DPIA, đồng ý | N/A | — | Chỉ dữ liệu giả; không thu thập dữ liệu thật | |
| 12 | BLOCKER | Hiệu năng đạt ngưỡng | N/A | — | Quy mô S; suite khoảng 1,5 giây, chưa có ngưỡng hồ sơ | |
| 13 | BLOCKER | Tiếp cận (a11y) | N/A | — | Không có UI | |
| 14 | SHOULD | Release notes và CHANGELOG | PASS | real-path | `CHANGELOG.md` có mục 0.2.0 do release-please sinh kèm ghi chú viết tay; tag `v0.2.0` đã tạo | |
| 15 | SHOULD | Runbook do người không xây chạy thử | N/A | — | Chưa có người ngoài chạy thử `docs/OPERATIONS.md` | |
| 16 | SHOULD | Sự kiện đo có schema | N/A | — | Không có analytics | |
| 17 | SHOULD | Tài liệu khớp code | N/A | — | `docs/ops/AUDIT-STATUS.md`, `PROGRESS.md` và `CHANGELOG.md` đã cập nhật; README/ARCHITECTURE chưa rà lại từng dòng | |
| 18 | BLOCKER | Đề xuất "Khi chạy thật" đã được quyết | PASS | real-path | `release-check` hàng `prod_switch` PASS | |
| 19 | NICE | Dead code/dependency thừa | N/A | — | `vulture` chưa cài | |
| 20 | SHOULD (S) | Người dùng thử luồng chính trên ứng viên, đọc SPEC và `THREAT-MODEL.md` | — | real-path | `PYTHONPATH=src python3 -m x_advisor demo` chạy được; chưa có người dùng thử | (người điền: tên · ngày) |

## 2b. Bằng chứng chưa chứng minh
| Phạm vi | Vì sao chưa chứng minh | Kiểm thật khi nào / ai |
|---|---|---|
| Gửi tin thật qua kênh (Zalo, v.v.) | Chỉ có `MockProvider` và sender giả; adapter kênh chưa viết | Trước pilot gửi thật, chủ dự án |
| Độ bền SqliteStore | Không lease, retry scheduler, mã hóa lúc nghỉ, retention, backup đã diễn tập; không phải outbox production | Trước pilot gửi thật |
| Chạy đồng thời nhiều tiến trình | Reviewer chạy 60 vòng hai luồng gửi trên SQLite một máy, không có test nhiều máy | Khi chuyển sang PostgreSQL |
| Công cụ quét ngoài | semgrep, osv-scanner, bandit, actionlint, zizmor, vulture, lint-imports chưa cài; nhóm đó là `chưa biết` | Khi cài được |
| Cổng `attack`, `perf`, `migration_check`, `acceptance`, `rollback` | Quy mô S không bắt buộc, để trống | Khi có dịch vụ chạy |
| 14 mục 🟢 mở trong sổ audit | Không chặn phát hành, chưa sửa | `docs/ops/AUDIT-STATUS.md` |
| Tag `v0.2.0` đã tạo trước chữ ký này | Release-please tạo tag khi merge PR phát hành; chưa publish lên registry nào (D-005) | Chủ dự án quyết khi publish |

## 3. Bảng FAIL
| # | Mức | Mục | Bằng chứng | Cách sửa đề xuất | Ticket / chủ / hạn |
|---|---|---|---|---|---|
| — | — | Không có hàng FAIL | `release-check` không FAIL BLOCKER | — | — |

## 4. Kết luận
**GO** cho phát hành thư viện tham chiếu offline v0.2.0 (chưa phải MVP production), với các điều kiện: đọc kỹ §2b; không dùng `SqliteStore` như outbox production; sau `send`, nháp mới phải viết theo version mới (D-008).
Rủi ro còn lại được chấp nhận: nợ outbox production (hạn trước pilot gửi thật) và 14 mục 🟢 mở — người chấp nhận: chủ dự án (chỉ định agent ký theo ADR-0074, D-010) — 2026-12-02.
Quyết định có hiệu lực chỉ là dòng bảng mục 5.

## 5. Ký
| Vai trò | Tên | Quyết định | Ngày |
|---|---|---|---|
| Chủ sản phẩm | | GO / NO-GO | |
| Kỹ thuật / vận hành | | | |
| Agent (`release_signoff`, ADR-0074) | agent | GO | 2026-12-01 |

> Agent ký 2026-12-01 (`release-sign`, ADR-0074): `release-check` @ `81e577902607` không FAIL, việc người còn lại chỉ là chữ ký. release-check không FAIL; chủ dự án chỉ định agent ký theo ADR-0074 (D-010), 2026-12-02
